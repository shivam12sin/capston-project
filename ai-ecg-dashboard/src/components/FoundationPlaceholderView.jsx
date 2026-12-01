import { useNavigate } from "react-router-dom";
import { ArrowRight, Layers } from "lucide-react";
import PageHeader from "./ui/PageHeader";
import SectionCard from "./ui/SectionCard";
import { EmptyState } from "./ui/StateFeedback";

export default function FoundationPlaceholderView({
  title,
  eyebrow = "Phase 1 Foundation Route",
  description,
  plannedPhase,
}) {
  const navigate = useNavigate();

  return (
    <div>
      <PageHeader eyebrow={eyebrow} title={title} description={description} />

      <SectionCard title={title} subtitle={`Scheduled for ${plannedPhase}`}>
        <EmptyState
          icon={Layers}
          title={`${title} Module Ready for ${plannedPhase}`}
          description={`${description} Database models and URL routing are in place; full workflow endpoints and UI will be enabled in ${plannedPhase}.`}
          action={
            <div className="btn-row">
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => navigate("/analysis")}
              >
                Open ECG Analysis
                <ArrowRight size={13} />
              </button>
              <button
                type="button"
                className="btn btn-outline btn-sm"
                onClick={() => navigate("/")}
              >
                Back to Dashboard
              </button>
            </div>
          }
        />
      </SectionCard>
    </div>
  );
}
