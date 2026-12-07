import { useEffect, useState } from "react";
import { fetchProfile, type AccessProfile } from "./access";

let cached: AccessProfile | null = null;

export function useAccessProfile(): AccessProfile | null {
  const [profile, setProfile] = useState<AccessProfile | null>(cached);
  useEffect(() => {
    if (cached) return;
    let live = true;
    void fetchProfile().then((value) => { cached = value; if (live) setProfile(value); }, () => undefined);
    return () => { live = false; };
  }, []);
  return profile;
}
