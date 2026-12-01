import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import type { AuditEntry, ClosedLot, Me, Player, RegistrationList, SettingsPayload } from "./types";

export const usePlayers = () => useQuery({ queryKey: ["players"], queryFn: () => api.get<Player[]>("/players") });
export const useSettings = () =>
  useQuery({ queryKey: ["settings"], queryFn: () => api.get<SettingsPayload>("/settings") });
export const useRegistrations = () =>
  useQuery({ queryKey: ["registrations"], queryFn: () => api.get<RegistrationList>("/registrations"), refetchInterval: 30_000 });
/** Pending sign-ups, for the admin's nav badge. */
export const usePendingRegistrations = (enabled: boolean) =>
  useQuery({
    queryKey: ["registrations", "summary"],
    queryFn: () => api.get<{ pending: number }>("/registrations/summary"),
    enabled,
    refetchInterval: 30_000,
  });
export const useUsers = (enabled = true) => useQuery({ queryKey: ["users"], queryFn: () => api.get<Me[]>("/users"), enabled });
export const useHistory = () => useQuery({ queryKey: ["history"], queryFn: () => api.get<ClosedLot[]>("/auction/history") });
export const useAudit = (enabled: boolean) =>
  useQuery({ queryKey: ["audit"], queryFn: () => api.get<AuditEntry[]>("/audit"), enabled });
