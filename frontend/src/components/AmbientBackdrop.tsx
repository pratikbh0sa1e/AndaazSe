import { useEffect, useState } from "react";

export function AmbientBackdrop() {
  const [active, setActive] = useState(true);

  useEffect(() => {
    const reduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) {
      setActive(false);
      return;
    }

    const onVisibility = () => {
      setActive(!document.hidden);
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  return (
    <div
      aria-hidden="true"
      className="no-print pointer-events-none fixed inset-0 -z-10 overflow-hidden"
    >
      <div
        className={`absolute -top-32 left-1/2 h-[32rem] w-[48rem] -translate-x-1/2 rounded-full opacity-35 blur-3xl transition-opacity duration-700 ${
          active ? "opacity-35" : "opacity-15"
        }`}
        style={{
          background:
            "radial-gradient(circle at center, var(--accent-soft) 0%, transparent 70%)",
        }}
      />
      <div
        className="absolute bottom-0 right-0 h-[24rem] w-[28rem] rounded-full opacity-20 blur-3xl"
        style={{
          background:
            "radial-gradient(circle at center, var(--warn-bg) 0%, transparent 70%)",
        }}
      />
    </div>
  );
}

export default AmbientBackdrop;
