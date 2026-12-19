"use client";

import { api } from "./api";

type RazorpayOrderResponse = {
  attempt_id: string;
  order_id: string;
  amount_paise: number;
  currency: string;
  key_id: string | null;
  mode: string;
};

type RazorpayVerifyResponse = {
  payment_id: string;
  receipt_number: string;
  allocated_paise: number;
  unapplied_paise: number;
};

type RazorpaySuccessPayload = {
  razorpay_payment_id: string;
  razorpay_order_id: string;
  razorpay_signature: string;
};

type RazorpayFailedPayload = {
  error?: {
    code?: string;
    description?: string;
    reason?: string;
  };
};

type RazorpayInstance = {
  open: () => void;
  on: (
    event: "payment.failed",
    handler: (response: RazorpayFailedPayload) => void,
  ) => void;
};

type RazorpayConstructor = new (options: Record<string, unknown>) => RazorpayInstance;

declare global {
  interface Window {
    Razorpay?: RazorpayConstructor;
  }
}

const CHECKOUT_SCRIPT_SRC = "https://checkout.razorpay.com/v1/checkout.js";
let scriptPromise: Promise<void> | null = null;

/**
 * Load Razorpay Standard Web Checkout script once in the browser.
 */
export function loadRazorpayScript(): Promise<void> {
  if (typeof window === "undefined") {
    return Promise.reject(new Error("Razorpay Checkout requires a browser."));
  }
  if (window.Razorpay) {
    return Promise.resolve();
  }
  if (scriptPromise) {
    return scriptPromise;
  }
  scriptPromise = new Promise<void>((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(
      `script[src="${CHECKOUT_SCRIPT_SRC}"]`,
    );
    if (existing) {
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener(
        "error",
        () => {
          scriptPromise = null;
          reject(new Error("Failed to load Razorpay Checkout script."));
        },
        { once: true },
      );
      return;
    }
    const script = document.createElement("script");
    script.src = CHECKOUT_SCRIPT_SRC;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => {
      scriptPromise = null;
      reject(new Error("Failed to load Razorpay Checkout script."));
    };
    document.body.appendChild(script);
  });
  return scriptPromise;
}

export class RazorpayCheckoutCancelledError extends Error {
  constructor() {
    super("Payment cancelled.");
    this.name = "RazorpayCheckoutCancelledError";
  }
}

/**
 * Create a backend Razorpay order, open Standard Checkout modal, and verify
 * the returned HMAC-SHA256 signature on the backend before resolving.
 */
export async function openRazorpayCheckout(params: {
  schoolId: string;
  invoiceId: string;
  amountPaise: number;
  invoiceNumber: string;
  schoolName?: string;
  learnerName?: string | null;
}): Promise<RazorpayVerifyResponse> {
  const { schoolId, invoiceId, amountPaise, invoiceNumber, schoolName, learnerName } = params;

  const [ord] = await Promise.all([
    api<RazorpayOrderResponse>(
      `/schools/${schoolId}/invoices/${invoiceId}/razorpay-order`,
      { amount_paise: amountPaise },
    ),
    loadRazorpayScript(),
  ]);

  const keyId = ord.key_id || process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID || "";
  if (!keyId) {
    throw new Error("Razorpay Key ID is not configured.");
  }
  const Razorpay = window.Razorpay;
  if (!Razorpay) {
    throw new Error("Razorpay Checkout failed to initialize.");
  }

  return new Promise<RazorpayVerifyResponse>((resolve, reject) => {
    let settled = false;
    const rzp = new Razorpay({
      key: keyId,
      amount: ord.amount_paise,
      currency: ord.currency,
      name: schoolName || "FirstGear Driving School",
      description: `Invoice ${invoiceNumber}${learnerName ? ` · ${learnerName}` : ""}`,
      order_id: ord.order_id,
      modal: {
        ondismiss: () => {
          if (settled) return;
          settled = true;
          reject(new RazorpayCheckoutCancelledError());
        },
      },
      handler: (response: RazorpaySuccessPayload) => {
        if (settled) return;
        settled = true;
        void api<RazorpayVerifyResponse>(
          `/schools/${schoolId}/payments/razorpay/verify`,
          {
            attempt_id: ord.attempt_id,
            razorpay_order_id: response.razorpay_order_id,
            razorpay_payment_id: response.razorpay_payment_id,
            razorpay_signature: response.razorpay_signature,
          },
        )
          .then(resolve)
          .catch((err) => reject(err));
      },
    });

    rzp.on("payment.failed", (resp) => {
      if (settled) return;
      settled = true;
      reject(
        new Error(
          resp.error?.description ||
            resp.error?.reason ||
            "Payment failed. Please try again.",
        ),
      );
    });

    rzp.open();
  });
}
