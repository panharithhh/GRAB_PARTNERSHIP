import { AuthLayout } from "@/components/auth/AuthLayout";
import { LoginForm } from "@/components/auth/LoginForm";

export default function LoginPage() {
  return (
    <AuthLayout title="Welcome back" description="Your workspace is ready. Sign in to continue.">
      <LoginForm />
    </AuthLayout>
  );
}
