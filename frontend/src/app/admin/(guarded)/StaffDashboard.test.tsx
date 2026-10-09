import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Staff, StaffWorkload } from "@/lib/api/staff";
import { StaffDashboard } from "./StaffDashboard";

vi.mock("@/lib/api/staff", () => ({ getStaffWorkload: vi.fn() }));

const staff = { name: "Meena S." } as Staff;
const workload = (over: Partial<StaffWorkload> = {}): StaffWorkload => ({
  to_pack_count: 0,
  packed_count: 0,
  out_for_delivery_count: 0,
  in_transit_count: 0,
  pending_returns_count: 0,
  pending_reviews_count: 0,
  unread_messages_count: 0,
  out_of_stock_count: 0,
  low_stock_variants: [],
  ...over,
});

describe("StaffDashboard", () => {
  it("starts with the most urgent queue that has work in it", () => {
    render(<StaffDashboard staff={staff} initialWorkload={workload({ packed_count: 2, pending_reviews_count: 1 })} />);
    expect(screen.getByRole("heading", { name: "Welcome, Meena" })).toBeInTheDocument();
    // Nothing to pack, so the greeting does not tell them to start there.
    expect(screen.getByTestId("staff-summary")).toHaveTextContent("2 things need your attention. Start with packed, ready to ship.");
    // Only that first row carries the filled button.
    expect(screen.getByRole("link", { name: "Hand over: Packed, ready to ship" })).toHaveClass("bg-accent");
    expect(screen.getByRole("link", { name: "Moderate: Reviews to moderate" })).not.toHaveClass("bg-accent");
  });

  it("says everything is clear, and quiets the zero rows, when nothing is waiting", () => {
    render(<StaffDashboard staff={staff} initialWorkload={workload()} />);
    expect(screen.getByTestId("staff-summary")).toHaveTextContent("You're all caught up.");
    expect(screen.getAllByText("All clear")).toHaveLength(6);
    // Zero rows stay reachable, named by what they open.
    expect(screen.getByRole("link", { name: "Open: Orders to pack" })).toHaveAttribute("href", "/admin/orders?status=confirmed");
  });

  it("never mentions revenue", () => {
    render(<StaffDashboard staff={staff} initialWorkload={workload({ to_pack_count: 5 })} />);
    expect(screen.queryByText(/revenue/i)).toBeNull();
  });
});
