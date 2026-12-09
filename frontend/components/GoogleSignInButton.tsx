"use client";

import { useEffect, useRef } from "react";

declare global {
  interface Window {
    google?: {
      accounts?: {
        id?: {
          initialize: (options: {
            client_id: string;
            nonce?: string;
            callback: (response: { credential?: string }) => void;
            ux_mode?: "popup" | "redirect";
          }) => void;
          renderButton: (
            parent: HTMLElement,
            options: {
              theme?: "outline" | "filled_blue" | "filled_black";
              size?: "large" | "medium" | "small";
              text?: "signin_with" | "signup_with" | "continue_with" | "signup";
              shape?: "rectangular" | "pill" | "circle" | "square";
              width?: number;
            }
          ) => void;
        };
      };
    };
  }
}

type Props = {
  clientId: string;
  nonce: string;
  onCredential: (credential: string) => void;
};

export function GoogleSignInButton({ clientId, nonce, onCredential }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const callbackRef = useRef(onCredential);
  callbackRef.current = onCredential;

  useEffect(() => {
    if (!clientId || !nonce || !containerRef.current) return;

    const renderGisButton = () => {
      const gis = window.google?.accounts?.id;
      if (!gis || !containerRef.current) return;
      containerRef.current.innerHTML = "";
      gis.initialize({
        client_id: clientId,
        nonce,
        ux_mode: "popup",
        callback: (response) => {
          if (response.credential) {
            callbackRef.current(response.credential);
          }
        },
      });
      gis.renderButton(containerRef.current, {
        theme: "outline",
        size: "large",
        text: "continue_with",
        shape: "rectangular",
        width: 380,
      });
    };

    if (window.google?.accounts?.id) {
      renderGisButton();
      return;
    }

    const existing = document.querySelector<HTMLScriptElement>(
      'script[src="https://accounts.google.com/gsi/client"]'
    );
    if (existing) {
      existing.addEventListener("load", renderGisButton);
      return () => existing.removeEventListener("load", renderGisButton);
    }

    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.addEventListener("load", renderGisButton);
    document.head.appendChild(script);

    return () => {
      script.removeEventListener("load", renderGisButton);
    };
  }, [clientId, nonce]);

  return (
    <div
      ref={containerRef}
      className="flex min-h-[42px] w-full items-center justify-center overflow-hidden"
      aria-label="Continue with Google"
    />
  );
}
