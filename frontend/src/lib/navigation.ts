import type { FeatureName } from "@/lib/features";
import {
  BarChart3,
  Bell,
  BriefcaseBusiness,
  CalendarClock,
  CalendarDays,
  Camera,
  CodeXml,
  Gem,
  Images,
  LayoutGrid,
  Leaf,
  Luggage,
  MessageCircle,
  Palette,
  ReceiptText,
  ScanFace,
  Settings,
  Shirt,
  ShoppingBag,
  Sparkles,
  Sun,
  Tag,
  Users,
  Vote,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  name: string;
  // Label for the phone bottom bar, where space is tight
  shortName?: string;
  path: string;
  icon: LucideIcon;
  // Hidden while this feature is switched off on the backend
  feature?: FeatureName;
}

export interface NavSection {
  title: string | null;
  items: NavItem[];
}

export const NAV_SECTIONS: NavSection[] = [
  {
    title: "Today & wardrobe",
    items: [
      { name: "Today", path: "/today", icon: Sun, feature: "daily_push" },
      { name: "Wardrobe", path: "/wardrobe", icon: LayoutGrid },
      { name: "Add clothes", shortName: "Add", path: "/upload", icon: Camera },
      { name: "Import orders", path: "/import", icon: ReceiptText, feature: "order_import" },
      { name: "Log a selfie", path: "/log-selfie", icon: ScanFace, feature: "selfie_logging" },
    ],
  },
  {
    title: "Plan",
    items: [
      { name: "Events", path: "/events", icon: CalendarClock, feature: "calendar_sync" },
      { name: "Trips", path: "/trips", icon: Luggage, feature: "trips" },
      { name: "Wear history", shortName: "History", path: "/calendar", icon: CalendarDays },
    ],
  },
  {
    title: "AI stylist",
    items: [
      { name: "Outfit ideas", shortName: "Ideas", path: "/outfits", icon: Sparkles },
      { name: "Stylist chat", shortName: "Chat", path: "/chat", icon: MessageCircle, feature: "chat_stylist" },
      { name: "Try-on", path: "/try-on", icon: Shirt, feature: "try_on" },
    ],
  },
  {
    title: "Money",
    items: [
      { name: "Shop the gaps", shortName: "Shop", path: "/shop", icon: ShoppingBag, feature: "shopping" },
      { name: "Resell", path: "/resell", icon: Tag, feature: "resale" },
      { name: "Plans", path: "/pricing", icon: Gem, feature: "billing" },
    ],
  },
  {
    title: "Social",
    items: [
      { name: "Ask friends", path: "/polls", icon: Vote, feature: "polls" },
      { name: "Lookbook", path: "/lookbook", icon: Images, feature: "lookbook" },
      { name: "Stylists", path: "/stylists", icon: Users, feature: "stylists" },
    ],
  },
  {
    title: "Insights",
    items: [
      { name: "Insights", path: "/insights", icon: BarChart3 },
      { name: "Impact", path: "/impact", icon: Leaf, feature: "sustainability" },
      { name: "Your taste", path: "/taste", icon: Palette, feature: "taste_model" },
    ],
  },
  {
    title: "Developer",
    items: [
      { name: "Stylist desk", path: "/stylist-desk", icon: BriefcaseBusiness, feature: "stylists" },
      { name: "Developers", path: "/developers", icon: CodeXml, feature: "b2b_api" },
    ],
  },
];

// Pinned to the bottom of the sidebar and the More sheet
export const ACCOUNT_ITEMS: NavItem[] = [
  { name: "Inbox", path: "/notifications", icon: Bell, feature: "daily_push" },
  { name: "Settings", path: "/settings", icon: Settings },
];

// Pages reachable by link only, still given a title in the top bar
export const EXTRA_TITLES: Record<string, string> = {
  "/billing/demo-checkout": "Checkout",
};

// The phone bottom bar shows these; everything else lives in the More sheet
export const PRIMARY_MOBILE_PATHS = ["/today", "/wardrobe", "/outfits", "/chat"];

const ALL_ITEMS = () => [...NAV_SECTIONS.flatMap((section) => section.items), ...ACCOUNT_ITEMS];

export function pageTitle(pathname: string): string {
  const match = ALL_ITEMS().find((item) => pathname === item.path || pathname.startsWith(`${item.path}/`));
  return match?.name ?? EXTRA_TITLES[pathname] ?? "Style Matrix";
}
