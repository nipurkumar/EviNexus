import type { ComponentProps } from "react";
import { Slot } from "radix-ui";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const styles = cva("button", {
  variants: {
    variant: { primary: "button-primary", secondary: "button-secondary", quiet: "button-quiet" },
  },
  defaultVariants: { variant: "primary" },
});

export function Button({ asChild, variant, className, type, ...props }:
  ComponentProps<"button"> & VariantProps<typeof styles> & { asChild?: boolean }) {
  const Component = asChild ? Slot.Root : "button";
  return <Component data-slot="button" type={asChild ? undefined : (type ?? "button")}
    className={cn(styles({ variant }), className)} {...props} />;
}
