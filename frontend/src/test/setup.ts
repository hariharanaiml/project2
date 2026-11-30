import "@testing-library/jest-dom/vitest";
import { vi } from "vitest";

const healthPayload = {
  status: "ok",
  service: "CareerOS AI",
  environment: "test",
  database: "connected",
};

// Polyfill localStorage for jsdom / Node 22+
const createStorageMock = () => {
  let store: Record<string, string> = {};
  return {
    getItem: (key: string) => store[key] ?? null,
    setItem: (key: string, value: string) => {
      store[key] = String(value);
    },
    removeItem: (key: string) => {
      delete store[key];
    },
    clear: () => {
      store = {};
    },
    key: (index: number) => Object.keys(store)[index] ?? null,
    get length() {
      return Object.keys(store).length;
    },
  };
};

const storageMock = createStorageMock();
Object.defineProperty(globalThis, "localStorage", {
  value: storageMock,
  writable: true,
});
Object.defineProperty(window, "localStorage", {
  value: storageMock,
  writable: true,
});

vi.stubGlobal(
  "fetch",
  async () =>
    new Response(JSON.stringify(healthPayload), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    }),
);
