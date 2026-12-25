import { AuthLayout } from "@/components/auth/AuthLayout";
import { ForgotPasswordForm } from "@/components/auth/ForgotPasswordForm";

export default function ForgotPasswordPage() {
  return (
    <AuthLayout
      title="Forgot your password?"
      description="No worries! Enter your registered email address and we'll send you a verification code."
      backHref="/login"
      backLabel="Back to login"
    >
      <ForgotPasswordForm />
    </AuthLayout>
  );
}
