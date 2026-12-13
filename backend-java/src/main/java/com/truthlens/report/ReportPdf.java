package com.truthlens.report;

import com.lowagie.text.Document;
import com.lowagie.text.DocumentException;
import com.lowagie.text.Element;
import com.lowagie.text.Font;
import com.lowagie.text.FontFactory;
import com.lowagie.text.Image;
import com.lowagie.text.PageSize;
import com.lowagie.text.Paragraph;
import com.lowagie.text.Phrase;
import com.lowagie.text.Rectangle;
import com.lowagie.text.pdf.ColumnText;
import com.lowagie.text.pdf.PdfPCell;
import com.lowagie.text.pdf.PdfPTable;
import com.lowagie.text.pdf.PdfPageEventHelper;
import com.lowagie.text.pdf.PdfWriter;
import java.awt.Color;
import java.io.ByteArrayOutputStream;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.List;
import java.util.Map;

/**
 * Renders a {@link ReportDocument} as a PDF forensic report. Uses the standard Helvetica font only, so text is limited to
 * Latin-1 characters; wording in {@link ReportText} respects that.
 */
public final class ReportPdf {

    private static final DateTimeFormatter TS = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss 'UTC'").withZone(ZoneOffset.UTC);
    private static final Color INK = new Color(0x1F, 0x29, 0x37);
    private static final Color MUTED = new Color(0x6B, 0x72, 0x80);
    private static final Color LINE = new Color(0xD1, 0xD5, 0xDB);
    private static final Color WARN_BG = new Color(0xFE, 0xF3, 0xC7);
    private static final Color MOCK_BG = new Color(0xFE, 0xE2, 0xE2);

    private static final Font TITLE = FontFactory.getFont(FontFactory.HELVETICA_BOLD, 20, INK);
    private static final Font H2 = FontFactory.getFont(FontFactory.HELVETICA_BOLD, 12.5f, INK);
    private static final Font BODY = FontFactory.getFont(FontFactory.HELVETICA, 9.5f, INK);
    private static final Font SMALL = FontFactory.getFont(FontFactory.HELVETICA, 8, MUTED);
    private static final Font BOLD = FontFactory.getFont(FontFactory.HELVETICA_BOLD, 9.5f, INK);
    private static final Font BIG = FontFactory.getFont(FontFactory.HELVETICA_BOLD, 17, INK);

    private ReportPdf() {}

    /** {@code images} maps "sequence:kind" (e.g. "3:gradcam") to PNG bytes for the visual-evidence section. */
    public static byte[] write(ReportDocument doc, String fingerprint, Map<String, byte[]> images) {
        Document pdf = new Document(PageSize.A4, 42, 42, 48, 54);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try {
            PdfWriter writer = PdfWriter.getInstance(pdf, out);
            writer.setPageEvent(new Footer(doc.reportId().substring(0, 8)));
            pdf.addTitle("TruthLens forensic analysis report");
            pdf.addSubject("Automated media authenticity assessment");
            pdf.addCreator(doc.generator());
            pdf.open();

            pdf.add(new Paragraph("TruthLens", FontFactory.getFont(FontFactory.HELVETICA_BOLD, 10, MUTED)));
            pdf.add(new Paragraph("Forensic analysis report", TITLE));
            pdf.add(spacer(4));
            pdf.add(keyValues(List.of(
                    row("Report ID", doc.reportId()),
                    row("Generated", TS.format(doc.generatedAt())),
                    row("Fingerprint (SHA-256)", fingerprint),
                    row("Schema", doc.schemaVersion()))));
            pdf.add(spacer(8));

            if ("MOCK".equals(doc.model().inferenceMode())) {
                pdf.add(box(ReportText.MOCK_NOTICE, MOCK_BG, true));
                pdf.add(spacer(6));
            }
            pdf.add(box(ReportText.NOTICE, WARN_BG, false));
            pdf.add(spacer(10));

            summary(pdf, doc);
            fileAndAnalysis(pdf, doc);
            modelAndCoverage(pdf, doc);
            items(pdf, doc);
            evidence(pdf, doc, images);
            if (!doc.evidence().isEmpty()) {
                pdf.newPage(); // keep the Limitations heading together with its text
            }
            limitations(pdf, doc);
            integrity(pdf, doc, fingerprint);

            pdf.close();
            return out.toByteArray();
        } catch (DocumentException e) {
            throw new IllegalStateException("Could not build the PDF report", e);
        }
    }

    // ---- sections ---------------------------------------------------------------------------------------------

    private static void summary(Document pdf, ReportDocument doc) throws DocumentException {
        pdf.add(h2("Result"));
        ReportDocument.ResultInfo r = doc.result();
        Color tone = switch (r.predictedClass() == null ? "" : r.predictedClass()) {
            case "MANIPULATED_LIKE" -> new Color(0xB9, 0x1C, 0x1C);
            case "REAL_LIKE" -> new Color(0x04, 0x78, 0x57);
            default -> new Color(0xB4, 0x53, 0x09);
        };
        Font verdict = FontFactory.getFont(FontFactory.HELVETICA_BOLD, 17, tone);
        pdf.add(new Paragraph(r.assessment(), verdict));
        if (r.caveat() != null) {
            pdf.add(new Paragraph(r.caveat(), BOLD));
            pdf.add(spacer(3));
        }
        if (r.truthScore() != null) {
            pdf.add(keyValues(List.of(
                    row("AI authenticity score", String.format("%.0f / 100", r.truthScore())),
                    row("Model confidence", r.confidence() == null ? "n/a" : String.format("%.0f%%", r.confidence() * 100)),
                    row("Manipulation risk", r.riskBand() == null ? "n/a" : r.riskBand().toLowerCase()))));
        } else {
            pdf.add(new Paragraph("No face could be scored in this file, so no score is given. The result is inconclusive, "
                    + "which is not the same as authentic.", BODY));
        }
        pdf.add(spacer(3));
        pdf.add(new Paragraph(r.scoreMeaning(), SMALL));
        pasteFinding(pdf, doc);
        pdf.add(spacer(8));
    }

    private static void pasteFinding(Document pdf, ReportDocument doc) throws DocumentException {
        ReportDocument.PasteInfo p = doc.paste();
        if (p == null) {
            return;
        }
        pdf.add(spacer(6));
        pdf.add(new Paragraph("Pasted-face check (face/neck seam)", BOLD));
        String status = switch (p.status()) {
            case "FLAGGED" -> "Possible pasted face";
            case "NOT_FLAGGED" -> "No face/neck mismatch found";
            default -> "Could not be assessed";
        };
        pdf.add(new Paragraph(status + (p.score() == null ? "" : String.format(" (paste score %.2f; %d of %d assessed items flagged)",
                p.score(), p.flaggedItems() == null ? 0 : p.flaggedItems(), p.assessedItems() == null ? 0 : p.assessedItems())), BODY));
        pdf.add(new Paragraph(p.message(), SMALL));
        if (p.raisedVerdict()) {
            pdf.add(new Paragraph("The overall assessment above was raised because of this finding.", BOLD));
        }
    }

    private static void fileAndAnalysis(Document pdf, ReportDocument doc) throws DocumentException {
        pdf.add(h2("File and analysis"));
        pdf.add(keyValues(List.of(
                row("File name", doc.file().name()),
                row("Media type", doc.file().mediaType()),
                row("File size", humanBytes(doc.file().sizeBytes())),
                row("Analysis ID", doc.analysis().analysisId()),
                row("Submitted", TS.format(doc.analysis().submittedAt())),
                row("Stored copy deleted by", TS.format(doc.analysis().retentionExpiresAt())))));
        pdf.add(spacer(8));
    }

    private static void modelAndCoverage(Document pdf, ReportDocument doc) throws DocumentException {
        pdf.add(h2("Model, settings and coverage"));
        ReportDocument.CoverageInfo c = doc.coverage();
        String coverage = switch (c.unit()) {
            case "frames" -> c.analysed() + " of " + c.total() + " frames sampled at even intervals"
                    + (c.durationSeconds() == null ? "" : " over " + String.format("%.1f", c.durationSeconds()) + " s")
                    + ", " + c.scored() + " with a usable face";
            case "pages" -> c.analysed() + " of " + c.total() + " pages rendered and analysed, " + c.scored()
                    + " with a usable face" + (c.pagesNotAnalysed().isEmpty() ? "" : "; not analysed: " + c.pagesNotAnalysed());
            default -> "1 image, " + (c.scored() != null && c.scored() > 0 ? "face found" : "no usable face");
        };
        pdf.add(keyValues(List.of(
                row("Inference mode", doc.model().inferenceMode() == null ? "n/a" : doc.model().inferenceMode()),
                row("Model version", doc.model().modelVersion() == null ? "n/a" : doc.model().modelVersion()),
                row("Preprocessing", doc.model().preprocessingVersion() == null ? "n/a" : doc.model().preprocessingVersion()),
                row("Aggregation", doc.model().aggregationStrategy()),
                row("Coverage", coverage))));
        pdf.add(spacer(8));
    }

    private static void items(Document pdf, ReportDocument doc) throws DocumentException {
        if (doc.items().isEmpty() || doc.items().size() == 1 && doc.coverage().unit().equals("image")) {
            return;
        }
        boolean video = doc.coverage().unit().equals("frames");
        pdf.add(h2(video ? "Frame-level results" : "Page-level results"));
        PdfPTable t = new PdfPTable(new float[] {1.2f, 1f, 1.6f, 3f});
        t.setWidthPercentage(100);
        for (String h : new String[] {video ? "Time" : "Page", "Score", "Assessment", "Notes"}) {
            t.addCell(cell(h, BOLD, new Color(0xF3, 0xF4, 0xF6)));
        }
        for (ReportDocument.ItemInfo i : doc.items()) {
            t.addCell(cell(video ? String.format("%.1f s", i.timestampSeconds() == null ? 0.0 : i.timestampSeconds())
                    : String.valueOf(i.pageNumber()), BODY, null));
            t.addCell(cell(i.truthScore() == null ? "-" : String.format("%.0f", i.truthScore()), BODY, null));
            t.addCell(cell(i.assessment(), BODY, null));
            t.addCell(cell((i.note() == null ? "" : i.note() + " ") + (i.hasHeatMaps() ? "Heat maps in the evidence section." : ""),
                    SMALL, null));
        }
        pdf.add(t);
        pdf.add(spacer(8));
    }

    private static void evidence(Document pdf, ReportDocument doc, Map<String, byte[]> images) throws DocumentException {
        List<Integer> sequences = doc.evidence().stream().map(ReportDocument.EvidenceInfo::itemSequenceNumber).distinct().toList();
        if (sequences.isEmpty()) {
            return;
        }
        pdf.newPage();
        pdf.add(h2("Visual evidence (model explanations)"));
        pdf.add(new Paragraph("Heat maps are model explanations, not proof of manipulation. They are produced only for the most "
                + "suspicious analysed faces.", SMALL));
        pdf.add(spacer(6));
        for (int seq : sequences) {
            ReportDocument.ItemInfo item = doc.items().stream().filter(x -> x.sequenceNumber() == seq).findFirst().orElse(null);
            String label = item == null ? "Item " + seq
                    : item.pageNumber() != null ? "Page " + item.pageNumber()
                    : item.timestampSeconds() != null ? String.format("Frame at %.1f s", item.timestampSeconds()) : "Image";
            String score = item == null || item.truthScore() == null ? "" : String.format(" - score %.0f, %s", item.truthScore(), item.assessment());
            pdf.add(new Paragraph(label + score, BOLD));
            List<String> kinds = doc.evidence().stream().filter(x -> x.itemSequenceNumber() == seq)
                    .map(ReportDocument.EvidenceInfo::kind).toList();
            PdfPTable row = new PdfPTable(kinds.size());
            row.setWidthPercentage(100);
            for (String kind : kinds) {
                PdfPCell c = new PdfPCell();
                c.setBorder(Rectangle.NO_BORDER);
                c.setPadding(3);
                byte[] png = images.get(seq + ":" + kind);
                try {
                    if (png != null) {
                        Image img = Image.getInstance(png);
                        img.scaleToFit(150, 150);
                        c.addElement(img);
                    } else {
                        c.addElement(new Paragraph("(image no longer available)", SMALL));
                    }
                } catch (java.io.IOException e) {
                    c.addElement(new Paragraph("(image could not be read)", SMALL));
                }
                c.addElement(new Paragraph(ReportText.method(kind), SMALL));
                row.addCell(c);
            }
            pdf.add(row);
            pdf.add(spacer(8));
        }
    }

    private static void limitations(Document pdf, ReportDocument doc) throws DocumentException {
        pdf.add(h2("Limitations"));
        for (String l : doc.limitations()) {
            Paragraph p = new Paragraph(new Phrase("- " + l, BODY));
            p.setSpacingAfter(3);
            pdf.add(p);
        }
        pdf.add(spacer(4));
        pdf.add(new Paragraph("Measured model performance", BOLD));
        pdf.add(new Paragraph(doc.modelPerformanceNote(), BODY));
        pdf.add(spacer(8));
    }

    private static void integrity(Document pdf, ReportDocument doc, String fingerprint) throws DocumentException {
        pdf.add(h2("Integrity and provenance"));
        pdf.add(new Paragraph("The fingerprint is the SHA-256 of this report's JSON content (the JSON export of the same report carries the "
                + "same value and can be checked independently, see docs/REPORTS.md). It shows whether the content was changed after "
                + "generation; it does not prove who created the analysed file. Generated by " + doc.generator() + ".", SMALL));
        pdf.add(new Paragraph(fingerprint, FontFactory.getFont(FontFactory.COURIER, 7.5f, INK)));
    }

    // ---- building blocks --------------------------------------------------------------------------------------

    private static Paragraph h2(String text) {
        Paragraph p = new Paragraph(text, H2);
        p.setSpacingBefore(4);
        p.setSpacingAfter(4);
        return p;
    }

    private static Paragraph spacer(float h) {
        Paragraph p = new Paragraph(" ", FontFactory.getFont(FontFactory.HELVETICA, h));
        p.setLeading(h);
        return p;
    }

    private static String[] row(String k, String v) {
        return new String[] {k, v == null ? "n/a" : v};
    }

    private static PdfPTable keyValues(List<String[]> rows) {
        PdfPTable t = new PdfPTable(new float[] {1.5f, 4f});
        t.setWidthPercentage(100);
        for (String[] r : rows) {
            PdfPCell k = cell(r[0], BOLD, null);
            PdfPCell v = cell(r[1], BODY, null);
            t.addCell(k);
            t.addCell(v);
        }
        return t;
    }

    private static PdfPCell cell(String text, Font font, Color bg) {
        PdfPCell c = new PdfPCell(new Phrase(text, font));
        c.setBorderColor(LINE);
        c.setBorderWidth(0.5f);
        c.setPadding(4);
        if (bg != null) {
            c.setBackgroundColor(bg);
        }
        return c;
    }

    private static PdfPTable box(String text, Color bg, boolean bold) {
        PdfPTable t = new PdfPTable(1);
        t.setWidthPercentage(100);
        PdfPCell c = new PdfPCell(new Phrase(text, bold ? BOLD : BODY));
        c.setBackgroundColor(bg);
        c.setBorderColor(LINE);
        c.setPadding(7);
        t.addCell(c);
        return t;
    }

    private static String humanBytes(long b) {
        if (b < 1024) {
            return b + " B";
        }
        if (b < 1024 * 1024) {
            return String.format("%.1f KB", b / 1024.0);
        }
        return String.format("%.1f MB", b / (1024.0 * 1024.0));
    }

    private static final class Footer extends PdfPageEventHelper {
        private final String id;

        Footer(String id) {
            this.id = id;
        }

        @Override
        public void onEndPage(PdfWriter writer, Document document) {
            Phrase p = new Phrase("TruthLens report " + id + "  |  page " + writer.getPageNumber()
                    + "  |  automated assessment, not forensic or legal proof", SMALL);
            ColumnText.showTextAligned(writer.getDirectContent(), Element.ALIGN_CENTER, p,
                    (document.right() + document.left()) / 2, document.bottom() - 22, 0);
        }
    }
}
