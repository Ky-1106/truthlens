package com.truthlens.analysis;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.truthlens.config.UploadProperties;
import java.nio.file.Path;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class ArtifactStoreTest {

    private static final byte[] PNG = {(byte) 0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A, 1, 2, 3};

    @TempDir
    Path tempDir;

    ArtifactStore store;
    UUID id = UUID.randomUUID();

    @BeforeEach
    void setUp() {
        store = new ArtifactStore(new UploadProperties(5, 5, 5, 1_000_000, 24, tempDir.toString()));
    }

    @Test
    void storesAndReadsBackAPng() throws Exception {
        String name = store.save(id, PNG);
        assertThat(name).endsWith(".png").doesNotContain("/").doesNotContain("\\");
        assertThat(store.read(id, name)).isEqualTo(PNG);
    }

    @Test
    void rejectsAnythingThatIsNotAPng() {
        assertThatThrownBy(() -> store.save(id, "<html>script</html>".getBytes())).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> store.save(id, new byte[0])).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> store.save(id, null)).isInstanceOf(IllegalArgumentException.class);
        assertThat(store.exists(id)).isFalse();
    }

    @Test
    void rejectsOversizedImages() {
        byte[] big = new byte[ArtifactStore.MAX_BYTES + 1];
        System.arraycopy(PNG, 0, big, 0, 8);
        assertThatThrownBy(() -> store.save(id, big)).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void blocksPathTraversalOnRead() {
        assertThatThrownBy(() -> store.read(id, "../../../secret.txt")).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void deleteAllRemovesTheFolderAndIsIdempotent() {
        store.save(id, PNG);
        store.save(id, PNG);
        assertThat(store.exists(id)).isTrue();
        store.deleteAll(id);
        assertThat(store.exists(id)).isFalse();
        store.deleteAll(id); // second call must not fail
    }

    @Test
    void analysesAreIsolatedFromEachOther() {
        UUID other = UUID.randomUUID();
        store.save(id, PNG);
        store.save(other, PNG);
        store.deleteAll(id);
        assertThat(store.exists(other)).isTrue();
    }
}
