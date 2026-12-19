import {
  Award,
  BadgeCheck,
  BarChart3,
  Bell,
  Blocks,
  BookOpen,
  Briefcase,
  CalendarCheck,
  CalendarClock,
  CarFront,
  ClipboardCheck,
  FileSearch,
  GraduationCap,
  IndianRupee,
  LayoutDashboard,
  MessageSquarePlus,
  RotateCcw,
  Route,
  Search,
  Settings,
  Share2,
  ShieldCheck,
  SunMoon,
  Users,
  Wrench,
} from "lucide-react";
import type { ActionIconId } from "../../lib/registry";

export function RegistryIcon({
  id,
  size = 18,
}: {
  id: ActionIconId;
  size?: number;
}) {
  switch (id) {
    case "overview":
      return <LayoutDashboard size={size} aria-hidden />;
    case "users":
      return <Users size={size} aria-hidden />;
    case "learners":
      return <GraduationCap size={size} aria-hidden />;
    case "instructors":
      return <Briefcase size={size} aria-hidden />;
    case "enquiries":
      return <MessageSquarePlus size={size} aria-hidden />;
    case "enrollments":
      return <ClipboardCheck size={size} aria-hidden />;
    case "courses":
      return <BookOpen size={size} aria-hidden />;
    case "availability":
      return <CalendarClock size={size} aria-hidden />;
    case "schedule":
      return <CalendarCheck size={size} aria-hidden />;
    case "finance":
      return <IndianRupee size={size} aria-hidden />;
    case "learning":
      return <Award size={size} aria-hidden />;
    case "licences":
      return <BadgeCheck size={size} aria-hidden />;
    case "reports":
      return <BarChart3 size={size} aria-hidden />;
    case "fleet":
      return <CarFront size={size} aria-hidden />;
    case "route_preview":
      return <Route size={size} aria-hidden />;
    case "garage":
      return <Wrench size={size} aria-hidden />;
    case "referrals":
      return <Share2 size={size} aria-hidden />;
    case "documents":
      return <FileSearch size={size} aria-hidden />;
    case "transport":
      return <ShieldCheck size={size} aria-hidden />;
    case "notifications":
      return <Bell size={size} aria-hidden />;
    case "settings":
      return <Settings size={size} aria-hidden />;
    case "extensions":
      return <Blocks size={size} aria-hidden />;
    case "search":
      return <Search size={size} aria-hidden />;
    case "theme":
      return <SunMoon size={size} aria-hidden />;
    case "reset":
      return <RotateCcw size={size} aria-hidden />;
  }
}
