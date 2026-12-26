import { toast, type ExternalToast } from "sonner";

export const notify = {
  success(message: string, options?: ExternalToast) {
    return toast.success(message, options);
  },
  error(message: string, options?: ExternalToast) {
    return toast.error(message, options);
  },
  warning(message: string, options?: ExternalToast) {
    return toast.warning(message, options);
  },
  info(message: string, options?: ExternalToast) {
    return toast.info(message, options);
  },
  loading(message: string, options?: ExternalToast) {
    return toast.loading(message, options);
  },
  dismiss(id?: string | number) {
    toast.dismiss(id);
  },
};
