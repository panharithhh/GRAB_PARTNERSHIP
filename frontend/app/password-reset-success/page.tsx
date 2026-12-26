import Link from "next/link";
import { Check } from "lucide-react";
import { AuthLayout } from "@/components/auth/AuthLayout";
import { Button } from "@/components/ui/button";

export default function PasswordResetSuccessPage() {
  return (
    <AuthLayout
      title="Password reset successful!"
      description="Your password has been updated successfully. You can now sign in using your new password."
    >
      <div className="grid gap-6 text-center">
        <div className="mx-auto grid size-16 animate-in zoom-in-75 place-items-center rounded-full bg-good-soft text-good duration-500" aria-hidden="true">
          <Check className="size-8" />
        </div>
        <Button asChild className="w-full">
          <Link href="/login">Back to login</Link>
        </Button>
      </div>
    </AuthLayout>
  );
}
