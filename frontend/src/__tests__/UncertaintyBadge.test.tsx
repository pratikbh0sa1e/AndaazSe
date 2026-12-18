import { render, screen } from "@testing-library/react";
import { UncertaintyBadge } from "../components/UncertaintyBadge";

describe("UncertaintyBadge", () => {
  it("renders Dadi's estimate with term, interpretation, evidence, and confidence", () => {
    render(
      <UncertaintyBadge
        uncertainty={{
          term: "thoda",
          interpretation: "roughly 2 tablespoons",
          evidence: "frame at 00:08",
          confidence: "medium",
        }}
      />
    );

    expect(screen.getByText(/Dadi's estimate/i)).toBeInTheDocument();
    expect(screen.getByText(/thoda/i)).toBeInTheDocument();
    expect(screen.getByText(/medium/i)).toBeInTheDocument();
    expect(screen.getByText(/roughly 2 tablespoons/i)).toBeInTheDocument();
    expect(screen.getByText(/frame at 00:08/i)).toBeInTheDocument();
  });
});
