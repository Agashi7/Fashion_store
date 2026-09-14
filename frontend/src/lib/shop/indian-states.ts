/**
 * `InlineAddressIn.state` / `AddressOut.state` are free-text columns —
 * nothing in the backend enforces a fixed list (StoreSettings.home_state
 * is the same free string). But unlike a product's colour or fabric,
 * "the states and union territories of India" is a real, fixed, publicly
 * defined list, not a guess at what this store's data happens to
 * contain — the same class of vocabulary as the PDP's size chart or the
 * PLP's size filter. A shopper picks their real state from a real list
 * instead of typing it freehand and risking a typo the tax/shipping
 * quote can't match.
 */
export const INDIAN_STATES = [
  "Andhra Pradesh",
  "Arunachal Pradesh",
  "Assam",
  "Bihar",
  "Chhattisgarh",
  "Goa",
  "Gujarat",
  "Haryana",
  "Himachal Pradesh",
  "Jharkhand",
  "Karnataka",
  "Kerala",
  "Madhya Pradesh",
  "Maharashtra",
  "Manipur",
  "Meghalaya",
  "Mizoram",
  "Nagaland",
  "Odisha",
  "Punjab",
  "Rajasthan",
  "Sikkim",
  "Tamil Nadu",
  "Telangana",
  "Tripura",
  "Uttar Pradesh",
  "Uttarakhand",
  "West Bengal",
  "Andaman and Nicobar Islands",
  "Chandigarh",
  "Dadra and Nagar Haveli and Daman and Diu",
  "Delhi",
  "Jammu and Kashmir",
  "Ladakh",
  "Lakshadweep",
  "Puducherry",
] as const;
