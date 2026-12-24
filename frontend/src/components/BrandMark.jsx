import { HeartPulse } from "lucide-react";

export default function BrandMark({ compact = false, subtitle }) {
  return (
    <div className={`cb-brand ${compact ? "cb-brand--compact" : ""}`}>
      <span className="cb-brand__mark" aria-hidden="true"><HeartPulse /></span>
      <span className="cb-brand__text">
        <span className="cb-brand__wordmark">ClinBridge</span>
        {subtitle && <span className="cb-brand__subtitle">{subtitle}</span>}
      </span>
    </div>
  );
}
