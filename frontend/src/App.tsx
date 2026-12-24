import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router-dom";
import { PageLoading } from "./components/ui/page-states";
import Dashboard from "./components/Dashboard";
import { Login } from "./components/Login";
import HomeRedirect from "./components/shell/HomeRedirect";

// Each page loads on first visit, which keeps the first download small
const Chat = lazy(() => import("./components/Chat"));
const DemoCheckout = lazy(() => import("./components/DemoCheckout"));
const Developers = lazy(() => import("./components/Developers"));
const Events = lazy(() => import("./components/Events"));
const ImageUpload = lazy(() => import("./components/ImageUpload"));
const ImpactShared = lazy(() => import("./components/ImpactShared"));
const ImportOrders = lazy(() => import("./components/ImportOrders"));
const Insights = lazy(() => import("./components/Insights"));
const LogSelfie = lazy(() => import("./components/LogSelfie"));
const Lookbook = lazy(() => import("./components/Lookbook"));
const LookbookPublic = lazy(() => import("./components/LookbookPublic"));
const Notifications = lazy(() => import("./components/Notifications"));
const OutfitCalendar = lazy(() => import("./components/OutfitCalendar"));
const OutfitIdeas = lazy(() => import("./components/OutfitIdeas"));
const PollVote = lazy(() => import("./components/PollVote"));
const Polls = lazy(() => import("./components/Polls"));
const Pricing = lazy(() => import("./components/Pricing"));
const Resell = lazy(() => import("./components/Resell"));
const Settings = lazy(() => import("./components/Settings"));
const Shop = lazy(() => import("./components/Shop"));
const StylistDesk = lazy(() => import("./components/StylistDesk"));
const Stylists = lazy(() => import("./components/Stylists"));
const Sustainability = lazy(() => import("./components/Sustainability"));
const Taste = lazy(() => import("./components/Taste"));
const Today = lazy(() => import("./components/Today"));
const TripShared = lazy(() => import("./components/TripShared"));
const Trips = lazy(() => import("./components/Trips"));
const TryOn = lazy(() => import("./components/TryOn"));
const Wardrobe = lazy(() => import("./components/Wardrobe"));

function App() {
  return (
    <div className="min-h-dvh bg-background">
      <Suspense fallback={<PageLoading />}>
        <Routes>
          <Route path="/login" element={<Login />} />

          {/* Public share links: no login, outside the app layout (see lib/publicRoutes.ts) */}
          <Route path="/p/poll/:token" element={<PollVote />} />
          <Route path="/p/trip/:token" element={<TripShared />} />
          <Route path="/p/u/:handle" element={<LookbookPublic />} />
          <Route path="/p/impact/:token" element={<ImpactShared />} />

          <Route element={<Dashboard />}>
            <Route path="/today" element={<Today />} />
            <Route path="/wardrobe" element={<Wardrobe />} />
            <Route path="/upload" element={<ImageUpload />} />
            <Route path="/outfits" element={<OutfitIdeas />} />
            <Route path="/calendar" element={<OutfitCalendar />} />
            <Route path="/insights" element={<Insights />} />
            <Route path="/settings" element={<Settings />} />

            {/* Daily habit */}
            <Route path="/notifications" element={<Notifications />} />
            <Route path="/events" element={<Events />} />
            <Route path="/trips" element={<Trips />} />

            {/* Chat stylist and import */}
            <Route path="/chat" element={<Chat />} />
            <Route path="/import" element={<ImportOrders />} />

            {/* Vision */}
            <Route path="/try-on" element={<TryOn />} />
            <Route path="/log-selfie" element={<LogSelfie />} />

            {/* Money */}
            <Route path="/shop" element={<Shop />} />
            <Route path="/resell" element={<Resell />} />
            <Route path="/pricing" element={<Pricing />} />
            <Route path="/billing/demo-checkout" element={<DemoCheckout />} />

            {/* Social */}
            <Route path="/polls" element={<Polls />} />
            <Route path="/lookbook" element={<Lookbook />} />
            <Route path="/stylists" element={<Stylists />} />
            <Route path="/stylist-desk" element={<StylistDesk />} />

            {/* Data moat */}
            <Route path="/impact" element={<Sustainability />} />
            <Route path="/taste" element={<Taste />} />
            <Route path="/developers" element={<Developers />} />
          </Route>
          <Route path="*" element={<HomeRedirect />} />
        </Routes>
      </Suspense>
    </div>
  );
}

export default App;
