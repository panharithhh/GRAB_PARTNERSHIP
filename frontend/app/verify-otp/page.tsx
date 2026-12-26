import { AuthLayout } from "@/components/auth/AuthLayout";
import { OtpVerificationForm } from "@/components/auth/OtpVerificationForm";

export default function VerifyOtpPage() {
  return (
    <AuthLayout
      title="Verify your email"
      description="We've sent a 6-digit verification code to your email address."
      backHref="/forgot-password"
      backLabel="Back to email"
    >
      <OtpVerificationForm />
    </AuthLayout>
  );
}
