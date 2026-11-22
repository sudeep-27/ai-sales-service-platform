import { CircleAlert, Inbox, Lock } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface StateProps {
  title: string;
  description?: string;
  action?: React.ReactNode;
  className?: string;
}

function StateLayout({
  icon: Icon,
  iconClassName,
  title,
  description,
  action,
  className,
  role,
}: StateProps & { icon: typeof Inbox; iconClassName: string; role?: "alert" }) {
  return (
    <div
      role={role}
      className={cn(
        "flex flex-col items-center justify-center gap-3 px-6 py-12 text-center",
        className,
      )}
    >
      <span className={cn("flex size-10 items-center justify-center rounded-full", iconClassName)}>
        <Icon aria-hidden className="size-5" />
      </span>
      <div className="max-w-sm space-y-1">
        <p className="font-medium">{title}</p>
        {description ? <p className="text-sm text-muted-foreground">{description}</p> : null}
      </div>
      {action}
    </div>
  );
}

export function EmptyState(props: StateProps) {
  return <StateLayout icon={Inbox} iconClassName="bg-secondary text-muted-foreground" {...props} />;
}

export function ErrorState({
  title = "Something went wrong",
  description,
  onRetry,
  className,
}: Partial<StateProps> & { onRetry?: () => void }) {
  return (
    <StateLayout
      role="alert"
      icon={CircleAlert}
      iconClassName="bg-danger-subtle text-danger"
      title={title}
      description={description}
      className={className}
      action={
        onRetry ? (
          <Button variant="outline" size="sm" onClick={onRetry}>
            Try again
          </Button>
        ) : undefined
      }
    />
  );
}

export function AccessDenied({ description }: { description: string }) {
  return (
    <StateLayout
      icon={Lock}
      iconClassName="bg-secondary text-muted-foreground"
      title="Not available for your role"
      description={description}
    />
  );
}
