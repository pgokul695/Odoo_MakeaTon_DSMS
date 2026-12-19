import { Route } from "lucide-react";
export default function Brand() {
  return (
    <div className="wordmark flex items-center gap-2.5 text-2xl">
      <span className="rounded-xl bg-primary p-2 text-[var(--on-primary)]">
        <Route aria-hidden size={23} />
      </span>
      FirstGear
    </div>
  );
}
