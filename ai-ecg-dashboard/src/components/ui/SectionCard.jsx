export default function SectionCard({ title, subtitle, headerRight, children, className = "" }) {
  return (
    <section className={`section-card ${className}`.trim()}>
      {(title || subtitle || headerRight) && (
        <div className="section-card-header">
          <div>
            {title && <h2 className="section-card-title">{title}</h2>}
            {subtitle && <p className="section-card-subtitle">{subtitle}</p>}
          </div>
          {headerRight && <div>{headerRight}</div>}
        </div>
      )}
      {children}
    </section>
  );
}
