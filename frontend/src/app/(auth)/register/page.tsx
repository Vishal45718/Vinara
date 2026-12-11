import type { Metadata } from "next";
import Link from "next/link";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";

export const metadata: Metadata = { title: "Create account" };

export default function RegisterPage() {
  return (
    <>
      <h1 className="mb-6 font-display text-2xl font-bold">Create your account</h1>
      <form className="flex flex-col gap-4">
        <Input id="name" name="name" label="Display name" autoComplete="nickname" disabled />
        <Input id="email" name="email" type="email" label="Email" autoComplete="email" disabled />
        <Input id="password" name="password" type="password" label="Password" autoComplete="new-password" disabled />
        <Button disabled className="mt-2">Create account</Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted">
        Already have an account? <Link href="/login" className="text-accent hover:text-accent-strong">Log in</Link>
      </p>
    </>
  );
}
