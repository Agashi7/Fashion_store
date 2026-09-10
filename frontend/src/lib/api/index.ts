import { createApiClient } from "./create-client";

// (shop)/ code imports customerApi; (admin)/ code imports staffApi.
// Never the other audience's client — see create-client.ts's docstring.
export const customerApi = createApiClient("customer");
export const staffApi = createApiClient("staff");

export type { paths as ApiPaths, components as ApiComponents } from "./schema";
