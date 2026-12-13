import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PasteNotice } from "./PasteNotice";

const base = { score: 0.9, assessedItems: 1, flaggedItems: 1, raisedVerdict: false };

describe("PasteNotice", () => {
  it("says 'possible' and never claims proof when a paste is flagged", () => {
    render(<PasteNotice paste={{ ...base, status: "FLAGGED", raisedVerdict: true, message: "Face and neck do not match. It is an indicator, not proof." }} />);
    expect(screen.getByText("Possible pasted face")).toBeInTheDocument();
    expect(screen.getByText(/not proof/)).toBeInTheDocument();
    expect(screen.getByText(/assessment above was raised/)).toBeInTheDocument();
    expect(screen.getByText(/Neck\/jaw/)).toBeInTheDocument();
  });

  it("reports a clear check quietly", () => {
    render(<PasteNotice paste={{ ...base, status: "NOT_FLAGGED", flaggedItems: 0, message: "x" }} />);
    expect(screen.getByRole("note")).toHaveTextContent(/no face\/neck mismatch found/);
    expect(screen.queryByText("Possible pasted face")).not.toBeInTheDocument();
  });

  it("explains why the neck could not be assessed", () => {
    render(<PasteNotice paste={{ ...base, status: "NOT_ASSESSABLE", score: null, message: "The face/neck seam could not be assessed: the neck is covered." }} />);
    expect(screen.getByRole("note")).toHaveTextContent(/the neck is covered/);
  });
});
