import { getVisibleNavigationGroups } from "./navigation";

function linksFor(role) {
  return getVisibleNavigationGroups(role).flatMap((group) => group.items.map((item) => item.to));
}

test("shows referral creation only to roles allowed to create referrals", () => {
  expect(linksFor("receiving_clinician")).not.toContain("/app/new");
  expect(linksFor("referring_clinician")).toContain("/app/new");
  expect(linksFor("admin")).toContain("/app/new");
});

test("navigation includes working workspace and coordination routes only", () => {
  const coordinatorLinks = linksFor("coordinator");
  expect(coordinatorLinks).toEqual([
    "/app",
    "/app/referrals",
    "/app/work-queue",
    "/app/tracking",
    "/app/directory",
  ]);
  expect(coordinatorLinks).not.toContain("/app/audit");
  expect(coordinatorLinks).not.toContain("/app/settings");
});
