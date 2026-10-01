import axios, { AxiosError, type AxiosAdapter, type InternalAxiosRequestConfig } from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as tokens from "@/lib/auth/tokens";
import { createApiClient } from "./create-client";

function unauthorized(config: InternalAxiosRequestConfig) {
  return new AxiosError("401", "ERR_BAD_REQUEST", config, null, {
    status: 401, statusText: "Unauthorized", data: {}, headers: {}, config,
  });
}

/** An API that answers 401 until `refreshed` flips, then 200. */
function stubApi() {
  const state = { refreshed: false, calls: [] as InternalAxiosRequestConfig[] };
  const adapter: AxiosAdapter = async (config) => {
    state.calls.push(config);
    if (!state.refreshed) throw unauthorized(config);
    return { status: 200, statusText: "OK", data: { ok: true }, headers: {}, config };
  };
  return { state, adapter };
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("cookie session client", () => {
  it("sends credentials plus the cookie-mode and CSRF headers on every request", async () => {
    const client = createApiClient("customer");
    const seen: InternalAxiosRequestConfig[] = [];
    client.defaults.adapter = async (config) => {
      seen.push(config);
      return { status: 200, statusText: "OK", data: {}, headers: {}, config };
    };
    await client.post("/customers/me", {});
    expect(seen[0].withCredentials).toBe(true);
    expect(seen[0].headers.get("X-Auth-Mode")).toBe("cookie");
    expect(seen[0].headers.get("X-CSRF-Protection")).toBe("1");
    expect(seen[0].headers.get("Authorization")).toBeUndefined(); // no token is ever attached by script
  });

  it("on a 401 refreshes the session once and retries the original request", async () => {
    const { state, adapter } = stubApi();
    const refresh = vi.spyOn(axios, "post").mockImplementation(async () => {
      state.refreshed = true;
      return { data: {} };
    });
    const client = createApiClient("customer");
    client.defaults.adapter = adapter;

    const response = await client.get("/customers/me");
    expect(response.data).toEqual({ ok: true });
    expect(refresh).toHaveBeenCalledOnce();
    expect(refresh.mock.calls[0][0]).toMatch(/\/customers\/token\/refresh$/);
    expect(state.calls).toHaveLength(2);
  });

  it("concurrent 401s share a single refresh", async () => {
    const { state, adapter } = stubApi();
    const refresh = vi.spyOn(axios, "post").mockImplementation(async () => {
      await new Promise((r) => setTimeout(r, 10));
      state.refreshed = true;
      return { data: {} };
    });
    const client = createApiClient("staff");
    client.defaults.adapter = adapter;

    await Promise.all([client.get("/a"), client.get("/b"), client.get("/c")]);
    expect(refresh).toHaveBeenCalledOnce();
    expect(refresh.mock.calls[0][0]).toMatch(/\/staff\/auth\/refresh$/);
  });

  it("when refresh fails it ends that audience's session and surfaces the original 401", async () => {
    const { adapter } = stubApi();
    vi.spyOn(axios, "post").mockRejectedValue(new Error("refresh 401"));
    const ended = vi.spyOn(tokens, "endSession");
    const client = createApiClient("customer");
    client.defaults.adapter = adapter;

    await expect(client.get("/customers/me")).rejects.toMatchObject({ response: { status: 401 } });
    expect(ended).toHaveBeenCalledWith("customer");
  });

  it("does not loop: a request that is still 401 after a successful refresh fails through", async () => {
    const calls: unknown[] = [];
    const refresh = vi.spyOn(axios, "post").mockResolvedValue({ data: {} });
    const client = createApiClient("customer");
    client.defaults.adapter = async (config) => {
      calls.push(config.url);
      throw unauthorized(config);
    };
    await expect(client.get("/customers/me")).rejects.toMatchObject({ response: { status: 401 } });
    expect(calls).toHaveLength(2);
    expect(refresh).toHaveBeenCalledOnce();
  });
});
