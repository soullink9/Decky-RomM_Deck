// The small bridge to Decky Loader and the Steam client.
//
// React and the UI components come from Decky Loader at runtime (Rollup's Decky preset maps "react" to the
// SP_REACT global and "@decky/ui" to DFL); the backend bridge comes from @decky/api, Decky's own library.
// This file names the pieces the plugin uses, so the rest of src/ imports them from one place.
import * as React from "react";
import {
  PanelSection, PanelSectionRow, ButtonItem, TextField, ToggleField, Field, DropdownItem, staticClasses, Navigation,
  Focusable as DeckyFocusable,
} from "@decky/ui";
import * as deckyApi from "@decky/api";

export { React };
export const { useState, useEffect, useRef } = React;
export { PanelSection, PanelSectionRow, ButtonItem, TextField, ToggleField, Field, DropdownItem, staticClasses, Navigation };
export { definePlugin } from "@decky/api";

/** Something the controller can move to (Steam's own Focusable); a plain div if it's missing. */
export const Focusable: any = DeckyFocusable || ((p: any) => React.createElement("div", p));

/** True while the Quick Access menu is open (Decky's own signal). On an older Decky without it,
 * always true: the panel then only checks which game you're on when it's first shown. */
export const useQuickAccessVisible: () => boolean = (deckyApi as any).useQuickAccessVisible || (() => true);

/** A function that calls a method on the Python Plugin class in main.py. */
export const callable = <A extends any[] = [], R = any>(method: string) =>
  deckyApi.callable<A, R>(method) as (...args: A) => Promise<R>;

/** Listen for an event the backend sends with decky.emit(); returns the handle removeEventListener needs. */
export const addEventListener = (event: string, fn: (...args: any[]) => void) => deckyApi.addEventListener(event, fn);
/** Stop listening (pass what addEventListener returned). */
export const removeEventListener = (event: string, fn: (...args: any[]) => void) =>
  deckyApi.removeEventListener(event, fn);
/** A Game Mode popup. */
export const toast = (title: string, body: string): void => { deckyApi.toaster.toast({ title, body }); };

/** Steam's own client API (read fresh each time; Steam can replace it after startup). */
export const steamApps = () => (window as any).SteamClient.Apps;
/** Wait `ms` milliseconds. */
export const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
