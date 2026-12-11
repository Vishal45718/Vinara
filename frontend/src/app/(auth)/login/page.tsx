import type { Metadata } from "next";
import Link from "next/link";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";

export const metadata: Metadata = { title: "Log in" };

export default function LoginPage() {
  return (
    <>
      <h1 className="mb-6 font-display text-2xl font-bold">Log in</h1>
      <form className="flex flex-col gap-4">
        <Input id="email" name="email" type="email" label="Email" autoComplete="email" disabled />
        <Input id="password" name="password" type="password" label="Password" autoComplete="current-password" disabled />
        <Button disabled className="mt-2">Log in</Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted">
        New here? <Link href="/register" className="text-accent hover:text-accent-strong">Create an account</Link>
      </p>
    </>
  );
}
