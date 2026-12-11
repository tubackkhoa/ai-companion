"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { useAuth } from "@/hooks/useAuth";
import { ApiError } from "@/services/api";

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const { login, register } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const isLogin = mode === "login";

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (isLogin) await login(email, password);
      else await register(email, password, name);
      router.replace("/chat");
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.status === 401 ? "Email hoặc mật khẩu không đúng. / Wrong email or password." : err.detail);
      } else setError("Network error — is the backend running?");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-dvh place-items-center px-4 py-10">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <div className="mb-2 grid size-11 place-items-center rounded-full bg-primary/15 text-xl" aria-hidden>
            🌸
          </div>
          <CardTitle className="text-xl">{isLogin ? "Chào mừng trở lại" : "Làm quen với Mai"}</CardTitle>
          <CardDescription>{isLogin ? "Welcome back. Sign in to keep talking." : "Create an account to start chatting."}</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={onSubmit} className="flex flex-col gap-4">
            {!isLogin && (
              <div className="flex flex-col gap-2">
                <Label htmlFor="name">Tên của bạn / Your name</Label>
                <Input id="name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="nickname" maxLength={120} />
              </div>
            )}
            <div className="flex flex-col gap-2">
              <Label htmlFor="email">Email</Label>
              <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor="password">Mật khẩu / Password</Label>
              <Input
                id="password"
                type="password"
                required
                minLength={isLogin ? 1 : 8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete={isLogin ? "current-password" : "new-password"}
              />
              {!isLogin && <p className="text-xs text-muted-foreground">At least 8 characters.</p>}
            </div>
            {error && (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            )}
            <Button type="submit" disabled={busy}>
              {busy ? "…" : isLogin ? "Đăng nhập / Sign in" : "Tạo tài khoản / Sign up"}
            </Button>
            <p className="text-center text-sm text-muted-foreground">
              {isLogin ? "Chưa có tài khoản? " : "Đã có tài khoản? "}
              <Link className="text-primary underline-offset-4 hover:underline" href={isLogin ? "/register" : "/login"}>
                {isLogin ? "Sign up" : "Sign in"}
              </Link>
            </p>
          </form>
        </CardContent>
      </Card>
    </main>
  );
}
