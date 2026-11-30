import { useState } from "react";
import { useApi } from "../../api/context";
import { Button } from "../ui/Button";
import { Input } from "../ui/Input";
import { Card } from "../ui/Card";
import { Cpu, CheckCircle2, ShieldCheck, Zap } from "lucide-react";

interface AuthProps {
  initialMode?: "login" | "signup";
  onSuccess: () => void;
  onGoToOps: () => void;
}

export function ProviderAuthPage({ initialMode = "signup", onSuccess, onGoToOps }: AuthProps) {
  const { client, setUser } = useApi();
  const [mode, setMode] = useState<"login" | "signup">(initialMode);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const u =
        mode === "signup"
          ? await client.signup(email, password)
          : await client.login(email, password);
      setUser(u);
      onSuccess();
    } catch (err: unknown) {
      if (err instanceof Error) {
        setError(err.message.replace(/^API Error \d+: /, ""));
      } else {
        setError("An unexpected error occurred.");
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-zinc-50 dark:bg-zinc-950 flex flex-col justify-center py-12 px-4 sm:px-6 lg:px-8">
      <div className="sm:mx-auto sm:w-full sm:max-w-md">
        <div className="flex justify-center items-center gap-2 mb-2">
          <div className="p-2 rounded-xl bg-accent-600 text-white shadow-sm">
            <Cpu className="w-6 h-6" />
          </div>
          <span className="text-xl font-bold tracking-tight text-zinc-900 dark:text-zinc-100">
            P2P Compute
          </span>
        </div>
        <h2 className="text-center text-2xl font-bold tracking-tight text-zinc-900 dark:text-zinc-100">
          {mode === "signup" ? "Share your GPU & Earn" : "Provider Sign In"}
        </h2>
        <p className="mt-2 text-center text-xs text-zinc-600 dark:text-zinc-400">
          {mode === "signup" ? (
            <>
              Already have an account?{" "}
              <button
                onClick={() => {
                  setMode("login");
                  setError(null);
                }}
                className="font-medium text-accent-600 hover:text-accent-500 underline"
              >
                Sign in
              </button>
            </>
          ) : (
            <>
              New to P2P Compute?{" "}
              <button
                onClick={() => {
                  setMode("signup");
                  setError(null);
                }}
                className="font-medium text-accent-600 hover:text-accent-500 underline"
              >
                Create a provider account
              </button>
            </>
          )}
        </p>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md">
        <Card className="p-6">
          <form className="space-y-4" onSubmit={handleSubmit}>
            {error && (
              <div
                role="alert"
                className="p-3 text-xs rounded-lg bg-red-50 text-red-700 dark:bg-red-950/50 dark:text-red-400 border border-red-200 dark:border-red-900"
              >
                {error}
              </div>
            )}

            <div>
              <label
                htmlFor="auth-email"
                className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1"
              >
                Email address
              </label>
              <Input
                id="auth-email"
                type="email"
                required
                autoComplete="email"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>

            <div>
              <label
                htmlFor="auth-pass"
                className="block text-xs font-medium text-zinc-700 dark:text-zinc-300 mb-1"
              >
                Password {mode === "signup" && "(min 8 characters)"}
              </label>
              <Input
                id="auth-pass"
                type="password"
                required
                minLength={mode === "signup" ? 8 : 1}
                autoComplete={mode === "signup" ? "new-password" : "current-password"}
                placeholder="••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>

            <Button
              type="submit"
              variant="primary"
              className="w-full mt-2"
              disabled={loading || (mode === "signup" && password.length < 8)}
            >
              {loading ? "Please wait..." : mode === "signup" ? "Create Account" : "Sign In"}
            </Button>
          </form>

          {mode === "signup" && (
            <div className="mt-6 pt-5 border-t border-zinc-100 dark:border-zinc-800 space-y-2 text-xs text-zinc-500 dark:text-zinc-400">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-emerald-600 flex-shrink-0" />
                <span>Isolated sandbox: user jobs cannot access your files.</span>
              </div>
              <div className="flex items-center gap-2">
                <Zap className="w-4 h-4 text-emerald-600 flex-shrink-0" />
                <span>Outbound only: zero open ports or static IPs required.</span>
              </div>
              <div className="flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 flex-shrink-0" />
                <span>Instant pause: you keep 100% control of your hardware.</span>
              </div>
            </div>
          )}
        </Card>

        <div className="mt-6 text-center">
          <button
            onClick={onGoToOps}
            className="text-xs text-zinc-400 hover:text-zinc-600 dark:hover:text-zinc-300 underline"
          >
            Looking for Operator Console? Open Admin view →
          </button>
        </div>
      </div>
    </div>
  );
}
