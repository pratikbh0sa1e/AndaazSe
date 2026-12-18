import { render, screen } from "@testing-library/react";
import { StepCard } from "../components/StepCard";

describe("StepCard", () => {
  it("renders step instruction, original spoken quote, sensory cues, and uncertainty badge", () => {
    render(
      <StepCard
        step={{
          step_number: 1,
          instruction: "Heat ghee in the kadhai.",
          spoken: "Kadhai mein thoda sa ghee daal do.",
          start: 0,
          end: 6,
          cues: ["ghee shimmers"],
          uncertainties: [
            {
              term: "thoda",
              interpretation: null,
              evidence: null,
              confidence: "low",
            },
          ],
        }}
        visualNote="frame at 00:04"
      />
    );

    expect(screen.getByText("Step 1")).toBeInTheDocument();
    expect(screen.getByText(/Heat ghee in the kadhai/i)).toBeInTheDocument();
    expect(screen.getByText(/Original spoken quote/i)).toBeInTheDocument();
    expect(screen.getByText(/Kadhai mein thoda sa ghee daal do/i)).toBeInTheDocument();
    expect(screen.getByText(/Cue: ghee shimmers/i)).toBeInTheDocument();
    expect(screen.getByText(/Visual: frame at 00:04/i)).toBeInTheDocument();
    expect(screen.getByText(/Dadi's estimate/i)).toBeInTheDocument();
  });
});
