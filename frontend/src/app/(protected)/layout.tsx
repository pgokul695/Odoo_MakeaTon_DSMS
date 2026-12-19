"use client";
import { WorkspaceProvider } from "../../components/WorkspaceContext";
import { AppShell } from "../../components/shell/AppShell";

export default function ProtectedLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <WorkspaceProvider>
      <AppShell>{children}</AppShell>
    </WorkspaceProvider>
  );
}
