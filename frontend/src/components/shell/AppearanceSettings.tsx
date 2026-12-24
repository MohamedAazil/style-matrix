import { useColorScheme, type ColorSchemePreference } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { Monitor, Moon, Sun, type LucideIcon } from "lucide-react";

const OPTIONS: { value: ColorSchemePreference; label: string; icon: LucideIcon }[] = [
  { value: "system", label: "System", icon: Monitor },
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
];

// Three-state theme choice for the settings page; the top bar has the quick toggle
export default function AppearanceSettings() {
  const { preference, system, setPreference } = useColorScheme();
  return (
    <section id="appearance" className="scroll-mt-24 rounded-2xl border bg-card p-4" aria-labelledby="appearance-title">
      <h3 id="appearance-title" className="text-sm font-semibold">Appearance</h3>
      <p className="mt-1 text-xs text-muted-foreground">Choose a theme, or follow your device (currently {system}).</p>
      <div role="radiogroup" aria-labelledby="appearance-title" className="mt-3 grid grid-cols-3 gap-2">
        {OPTIONS.map((option) => {
          const active = preference === option.value;
          return (
            <button
              key={option.value}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => setPreference(option.value)}
              className={cn(
                "flex flex-col items-center gap-1.5 rounded-xl border px-3 py-3 text-sm font-medium transition-colors",
                active ? "border-primary bg-primary/10 text-foreground" : "text-muted-foreground hover:bg-accent hover:text-foreground",
              )}
            >
              <option.icon className={cn("size-5", active && "text-brand")} />
              {option.label}
            </button>
          );
        })}
      </div>
    </section>
  );
}
