"use client"

import {
  CircleCheckIcon,
  InfoIcon,
  Loader2Icon,
  OctagonXIcon,
  TriangleAlertIcon,
} from "lucide-react"
import { useTheme } from "next-themes"
import { Toaster as Sonner, type ToasterProps } from "sonner"

const Toaster = ({ ...props }: ToasterProps) => {
  const { theme = "system" } = useTheme()

  return (
    <Sonner
      theme={theme as ToasterProps["theme"]}
      position="top-right"
      richColors
      closeButton
      expand={false}
      duration={4000}
      offset={{ top: 20, right: 20 }}
      mobileOffset={{ top: 12, right: 12, left: 12 }}
      className="toaster group"
      icons={{
        success: <CircleCheckIcon className="size-4" />,
        info: <InfoIcon className="size-4" />,
        warning: <TriangleAlertIcon className="size-4" />,
        error: <OctagonXIcon className="size-4" />,
        loading: <Loader2Icon className="size-4 animate-spin" />,
      }}
      style={
        {
          "--normal-bg": "var(--popover)",
          "--normal-text": "var(--popover-foreground)",
          "--normal-border": "var(--border)",
          "--border-radius": "var(--radius)",
        } as React.CSSProperties
      }
      toastOptions={{
        classNames: {
          toast: "border bg-card text-foreground shadow-decision",
          success: "border-good bg-good-soft text-good",
          error: "border-danger bg-danger-soft text-danger",
          warning: "border-wait bg-wait-soft text-wait",
          info: "border-info bg-info-soft text-info",
          loading: "border bg-card text-foreground",
          closeButton: "border-border bg-card text-muted-foreground hover:bg-accent",
        },
      }}
      {...props}
    />
  )
}

export { Toaster }
