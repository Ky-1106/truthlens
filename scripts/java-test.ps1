# Compiles the Java backend and runs its tests WITHOUT Maven (uses the compiled-library list in target\deps.txt and the jars in ~/.m2).
#   powershell -ExecutionPolicy Bypass -File scripts\java-test.ps1 [-NoTests]
# Output goes to backend-java\target\classes and target\test-classes. Run Maven once (scripts\dev-start.ps1) if deps.txt is missing.
param([switch]$NoTests)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend-java"
$repo = Join-Path $env:USERPROFILE ".m2\repository"

$jars = foreach ($line in Get-Content (Join-Path $backend "target\deps.txt")) {
    if ($line -match '^\s+([^:\s]+):([^:]+):jar:(?:([^:]+):)?([^:]+):(compile|runtime|test)') {
        $g, $a, $c, $v = $Matches[1], $Matches[2], $Matches[3], $Matches[4]
        $name = if ($c) { "$a-$v-$c.jar" } else { "$a-$v.jar" }
        $path = Join-Path $repo (($g -replace '\.', '\') + "\$a\$v\$name")
        if (-not (Test-Path $path)) { throw "Missing library: $path" }
        $path
    }
}
# JUnit launcher (not in deps.txt): the version that matches junit-platform-commons/engine in deps.txt
$platformVersion = (Select-String -Path (Join-Path $backend "target\deps.txt") -Pattern 'junit-platform-commons:jar:([^:]+):').Matches[0].Groups[1].Value
$launcher = Get-Item (Join-Path $repo "org\junit\platform\junit-platform-launcher\$platformVersion\junit-platform-launcher-$platformVersion.jar")
$classes = Join-Path $backend "target\classes"
$testClasses = Join-Path $backend "target\test-classes"
$cp = (@($classes) + $jars + @($launcher.FullName)) -join ';'

Remove-Item $classes, $testClasses -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $classes, $testClasses | Out-Null
Copy-Item (Join-Path $backend "src\main\resources\*") $classes -Recurse
$main = Get-ChildItem (Join-Path $backend "src\main\java") -Recurse -Filter *.java | ForEach-Object { $_.FullName }
& javac -parameters -d $classes -cp $cp $main
if ($LASTEXITCODE -ne 0) { throw "Main sources did not compile" }
Write-Host "Main sources compiled."
if ($NoTests) { return }

if (Test-Path (Join-Path $backend "src\test\resources")) { Copy-Item (Join-Path $backend "src\test\resources\*") $testClasses -Recurse }
$tests = Get-ChildItem (Join-Path $backend "src\test\java") -Recurse -Filter *.java | ForEach-Object { $_.FullName }
$runner = Join-Path $env:TEMP "TruthLensRunTests.java"
@'
import org.junit.platform.launcher.*;
import org.junit.platform.launcher.core.*;
import org.junit.platform.launcher.listeners.*;
import static org.junit.platform.engine.discovery.DiscoverySelectors.selectPackage;
public class TruthLensRunTests {
    public static void main(String[] a) {
        var request = LauncherDiscoveryRequestBuilder.request().selectors(selectPackage("com.truthlens")).build();
        var listener = new SummaryGeneratingListener();
        LauncherFactory.create().execute(request, listener);
        var s = listener.getSummary();
        s.printFailuresTo(new java.io.PrintWriter(System.out), 15);
        System.out.println("tests found: " + s.getTestsFoundCount() + ", passed: " + s.getTestsSucceededCount() + ", failed: " + s.getTestsFailedCount() + ", skipped: " + s.getTestsSkippedCount());
        System.exit(s.getTestsFailedCount() == 0 && s.getContainersFailedCount() == 0 ? 0 : 1);
    }
}
'@ | Set-Content $runner -Encoding ascii
& javac -parameters -d $testClasses -cp "$cp" $tests $runner
if ($LASTEXITCODE -ne 0) { throw "Test sources did not compile" }
Push-Location $backend
& java -cp "$testClasses;$cp" TruthLensRunTests
$code = $LASTEXITCODE
Pop-Location
exit $code
