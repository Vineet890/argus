import { FormEvent, useState } from "react";
import { ArrowLeft, Eye, EyeOff, Moon, Sun } from "lucide-react";

import { VeridictLockup, VeridictMark } from "@/components/VeridictLogo";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

interface Props {
  theme: "light" | "dark";
  onToggleTheme: () => void;
  onBackToLanding: () => void;
  onEnterDemo: () => void;
  onLogin: (username: string, password: string) => Promise<void>;
  error: string | null;
}

/**
 * Calm, symmetrical luxury sign-in chamber (Linear × Clerk × Attio × Mercury).
 * Cohesive across Obsidian Dark and Alabaster Light with generous breathing room.
 */
export function AuthView({
  theme,
  onToggleTheme,
  onBackToLanding,
  onEnterDemo,
  onLogin,
  error,
}: Props) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      await onLogin(username, password);
      setPassword("");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col">
      {/* Minimal edge navigation */}
      <header className="flex h-[72px] items-center justify-between border-b border-border bg-background px-6 lg:px-10">
        <button
          onClick={onBackToLanding}
          className="inline-flex cursor-pointer items-center gap-2 text-[13px] font-medium text-muted-foreground hover:text-foreground motion-micro"
        >
          <ArrowLeft className="size-3.5" />
          Back to Veridict
        </button>

        <Button variant="ghost" size="icon" onClick={onToggleTheme} aria-label="Toggle theme">
          {theme === "dark" ? <Sun /> : <Moon />}
        </Button>
      </header>

      {/* Centered sculpted authentication chamber */}
      <main className="flex flex-1 items-center justify-center px-6 pb-20 pt-8">
        <div className="w-full max-w-[380px]">
          <div className="mb-10 flex justify-center">
            <VeridictLockup size={28} />
          </div>

          <div className="surface-sheet rounded-[12px] p-8 sm:p-10">
            <div className="text-center">
              <VeridictMark size={28} className="mx-auto mb-5 text-foreground opacity-90 sm:hidden" />
              <h1 className="font-display text-[38px] leading-[1.05] text-foreground">
                Welcome back.
              </h1>
              <p className="mt-2.5 text-[13.5px] text-muted-foreground">
                Sign in to access your workspace.
              </p>
            </div>

            {error && (
              <Alert variant="destructive" className="mt-6">
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}

            <form onSubmit={handleSubmit} className="mt-8 space-y-5">
              <div className="space-y-2">
                <label htmlFor="login-user" className="block text-[12px] font-medium text-foreground">
                  Username
                </label>
                <Input
                  id="login-user"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  autoComplete="username"
                  placeholder="Enter your username"
                  className="h-10"
                  required
                />
              </div>

              <div className="space-y-2">
                <label htmlFor="login-pass" className="block text-[12px] font-medium text-foreground">
                  Password
                </label>
                <div className="relative">
                  <Input
                    id="login-pass"
                    type={showPassword ? "text" : "password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="current-password"
                    placeholder="Enter your password"
                    className="h-10 pr-10"
                    required
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    className="absolute right-2.5 top-2.5 cursor-pointer rounded-[4px] p-0.5 text-muted-foreground hover:text-foreground"
                  >
                    {showPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                  </button>
                </div>
              </div>

              <Button type="submit" size="lg" className="mt-2 h-10 w-full" disabled={submitting}>
                {submitting ? "Signing in…" : "Continue"}
              </Button>
            </form>

            <div className="relative my-7">
              <div className="absolute inset-0 flex items-center">
                <div className="w-full border-t border-border" />
              </div>
              <div className="relative flex justify-center">
                <span className="bg-card px-3 text-[11px] uppercase tracking-[0.08em] text-muted-foreground">
                  or
                </span>
              </div>
            </div>

            <Button variant="outline" size="lg" className="h-10 w-full" onClick={onEnterDemo}>
              Continue with sample data
            </Button>
          </div>

          <p className="mt-7 text-center text-[11.5px] leading-relaxed text-muted-foreground">
            Accounts are provisioned by your workspace administrator.
            <br />
            Decision-support demonstration — not investment advice.
          </p>
        </div>
      </main>
    </div>
  );
}
