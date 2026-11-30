export default function WorkflowStepper({ steps }) {
  return (
    <div className="stepper-grid">
      {steps.map((step, idx) => (
        <div
          key={step.title}
          className={`stepper-node ${step.status || ""}`.trim()}
        >
          <span className="stepper-index">
            Step {idx + 1}
            {step.statusLabel ? ` · ${step.statusLabel}` : ""}
          </span>
          <span className="stepper-title">{step.title}</span>
          {step.description && <span className="stepper-desc">{step.description}</span>}
        </div>
      ))}
    </div>
  );
}
