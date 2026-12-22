// Reading the non-Steam cards ("shortcuts") Steam's library has.
import { steamApps } from "./decky";

/** A card's command as Steam reports it for an existing card. */
export type Details = { exe: string; options: string; startDir: string };

export const SHORTCUT = 1073741824; // Steam's app type for non-Steam games

/** Steam's app details, cut down to the card's command (null if Steam gave nothing). */
function toDetails(d: any): Details | null {
  if (!d) return null;
  return {
    exe: d.strShortcutExe || "",
    options: d.strShortcutLaunchOptions || d.strLaunchOptions || "",
    startDir: d.strShortcutStartDir || "",
  };
}

/** A card's command, as Steam has it. Steam only hands over a card's details through a callback,
 * so this waits for it (3 s at most; null if Steam doesn't answer). */
export function appDetails(appId: number): Promise<Details | null> {
  return new Promise((resolve) => {
    const done = (d: any) => resolve(toDetails(d));  // (called once: from the cache, Steam, or the timeout)
    const cached = (window as any).appDetailsStore?.GetAppDetails?.(appId);
    if (cached?.strShortcutExe) return done(cached);
    let reg: any;
    const timer = setTimeout(() => { reg?.unregister?.(); done(null); }, 3000);
    reg = steamApps().RegisterForAppDetails(appId, (d: any) => {
      clearTimeout(timer);
      reg?.unregister?.();
      done(d);
    });
  });
}
