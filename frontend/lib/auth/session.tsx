"use client";
import { createContext, useContext } from "react";
export type Membership = {
  organizationId: string;
  name: string;
  role: "viewer" | "operator" | "admin";
};
// Integration interface only, NOT a claim that this backend endpoint exists.
// A future provider must obtain these values from a verified server session.
export type SessionState =
  | { status: "blocked" }
  | {
      status: "authenticated";
      user: { id: string; email: string };
      memberships: Membership[];
      organizationId: string;
      selectOrganization: (id: string) => void;
    };
export const SessionContext = createContext<SessionState>({
  status: "blocked",
});
export const useSession = () => useContext(SessionContext);
export function selectedMembership(session: SessionState) {
  return session.status === "authenticated"
    ? session.memberships.find(
        (m) => m.organizationId === session.organizationId,
      )
    : undefined;
}
export const sessionBlocker =
  "Secure sign-in is not available yet. Your workspace data will appear once browser sessions are connected.";
