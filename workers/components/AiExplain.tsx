"use client";

import { AlertCircle, Sparkles } from "lucide-react";
import { useState } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

export default function AiExplain({
  id,
  language,
}: {
  id: string;
  language: string;
}) {
  const [explanation, setExplanation] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleExplain = async () => {
    setIsLoading(true);
    setError(null);

    try {
      const response = await fetch(`/api/paste/${id}/explain`, {
        method: "POST",
      });

      if (!response.ok) {
        const { detail, title } = (await response.json().catch(() => ({}))) as {
          detail?: string;
          title?: string;
        };
        throw new Error(detail ?? title ?? "Failed to generate explanation");
      }

      const { explanation } = (await response.json()) as {
        explanation: string;
      };
      setExplanation(explanation);
    } catch (caughtError) {
      console.error("Failed to generate explanation:", caughtError);
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "Something went wrong",
      );
    } finally {
      setIsLoading(false);
    }
  };

  if (language === "text") {
    return null;
  }

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
        <div>
          <CardTitle className="text-lg">AI Explanation</CardTitle>
          <CardDescription>
            Get an AI-generated explanation of this code
          </CardDescription>
        </div>
        {!explanation && !isLoading && (
          <Button onClick={handleExplain} disabled={isLoading}>
            <Sparkles className="h-4 w-4" />
            Explain this code
          </Button>
        )}
      </CardHeader>
      <CardContent aria-live="polite">
        {error && (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        {isLoading && (
          <div className="space-y-2">
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-3/4" />
          </div>
        )}

        {explanation && (
          <div className="whitespace-pre-wrap text-muted-foreground">
            {explanation}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
