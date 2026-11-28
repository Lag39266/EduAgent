// Shared top navigation, injected into every page's header so students can
// jump between sections from anywhere, not just by walking the
// create -> solve -> review flow.
//
// The tabs are organised into categories:
//   Learn    -> Build, Practice (the Daily Challenge)
//   Progress -> Leaderboard, Profile
//
// To add, remove, reorder, or rename a tab or a category: edit NAV_GROUPS
// below. "icon" must be a name from the Phosphor icon set (phosphoricons.com)
// - the code just adds "ph-" in front of it. "href" must match a page route
// in backend/app/main.py.

const NAV_GROUPS = [
  {
    label: "Learn",
    links: [
      { href: "/create", label: "Build", icon: "git-fork" },
      { href: "/daily", label: "Practice", icon: "calendar-check" },
    ],
  },
  {
    label: "Progress",
    links: [
      { href: "/leaderboard", label: "Leaderboard", icon: "trophy" },
      { href: "/profile", label: "Profile", icon: "user-circle" },
    ],
  },
];

function isCurrentPage(href) {
  const currentPath = window.location.pathname;
  if (currentPath === href) {
    return true;
  }
  // "/" shows the same page as "/create", so Build is active there too.
  if (href === "/create" && currentPath === "/") {
    return true;
  }
  return false;
}

function buildLink(link) {
  const anchor = document.createElement("a");
  anchor.href = link.href;
  anchor.className = "page-nav-link";
  if (isCurrentPage(link.href)) {
    anchor.classList.add("active");
    anchor.setAttribute("aria-current", "page");
  }

  const icon = document.createElement("i");
  icon.className = `ph-duotone ph-${link.icon}`;
  icon.setAttribute("aria-hidden", "true");

  const text = document.createElement("span");
  text.textContent = link.label;

  anchor.append(icon, text);
  return anchor;
}

export function renderNav(mountId = "pageNav") {
  const mount = document.getElementById(mountId);
  if (!mount) return;

  const nav = document.createElement("nav");
  nav.className = "page-nav";
  nav.setAttribute("aria-label", "EduAgent sections");

  NAV_GROUPS.forEach((group) => {
    // One category: a small label ("LEARN") followed by its tabs.
    const groupElement = document.createElement("div");
    groupElement.className = "page-nav-group";
    groupElement.setAttribute("role", "group");
    groupElement.setAttribute("aria-label", group.label);

    const groupLabel = document.createElement("span");
    groupLabel.className = "page-nav-group-label";
    groupLabel.textContent = group.label;
    groupLabel.setAttribute("aria-hidden", "true"); // already announced via aria-label
    groupElement.appendChild(groupLabel);

    group.links.forEach((link) => {
      groupElement.appendChild(buildLink(link));
    });

    nav.appendChild(groupElement);
  });

  mount.replaceChildren(nav);
}
