import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { OrderPipeline } from "./OrderPipeline";

const stages = [
  { key: "confirmed", label: "Confirmed", hint: "Waiting to be packed", count: 3, active: true, href: "/admin/orders?status=confirmed", action: "Pack these" },
  { key: "packed", label: "Packed", hint: "Ready for the courier", count: 0, active: true, href: "/admin/orders?status=packed", action: "Hand over" },
  { key: "delivered", label: "Delivered", hint: "In the last 7 days", count: 9 },
];

describe("OrderPipeline", () => {
  it("lists every stage in order with its count", () => {
    render(<OrderPipeline stages={stages} label="Order pipeline" />);
    const items = within(screen.getByRole("list", { name: "Order pipeline" })).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual([
      expect.stringContaining("3Confirmed"),
      expect.stringContaining("0Packed"),
      expect.stringContaining("9Delivered"),
    ]);
  });

  it("offers the action link only while a stage has orders, and names what it opens", () => {
    render(<OrderPipeline stages={stages} label="Order pipeline" />);
    const pack = screen.getByRole("link", { name: /Pack these/ });
    expect(pack).toHaveAttribute("href", "/admin/orders?status=confirmed");
    expect(pack).toHaveAccessibleName("Pack these: confirmed orders");
    expect(screen.queryByRole("link", { name: /Hand over/ })).toBeNull(); // 0 packed: nothing to hand over
    expect(screen.getAllByRole("link")).toHaveLength(1); // delivered has no action at all
  });
});
