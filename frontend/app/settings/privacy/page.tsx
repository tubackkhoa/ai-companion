"use client";

import { Download, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";

export default function PrivacyPage() {
  const { user, logout } = useAuth();
  const router = useRouter();
  const [confirmText, setConfirmText] = useState("");
  const [busy, setBusy] = useState(false);

  async function exportData() {
    try {
      const data = await api.exportData();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `mai-export-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      toast.error("Export failed");
    }
  }

  async function deleteAccount() {
    setBusy(true);
    try {
      await api.deleteAccount();
      await logout().catch(() => undefined);
      toast.success("Tài khoản đã được xoá / Account deleted");
      router.replace("/register");
    } catch {
      toast.error("Couldn't delete the account");
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Dữ liệu của bạn / Your data</CardTitle>
          <CardDescription>
            Conversations, memories and images are stored on this server and only used to talk with you. Voice audio is processed
            locally and is not recorded.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Button variant="outline" onClick={exportData}>
            <Download /> Tải xuống dữ liệu / Export (JSON)
          </Button>
        </CardContent>
      </Card>

      <Card className="border-destructive/30">
        <CardHeader>
          <CardTitle>Xoá tài khoản / Delete account</CardTitle>
          <CardDescription>
            Permanently deletes your account, all conversations, memories, images and settings. This cannot be undone.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3 sm:flex-row">
          <Input
            placeholder={`Type ${user?.email ?? "your email"} to confirm`}
            value={confirmText}
            onChange={(e) => setConfirmText(e.target.value)}
            aria-label="Confirm email"
          />
          <Button variant="destructive" disabled={busy || confirmText !== user?.email} onClick={deleteAccount}>
            <Trash2 /> Delete account
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
