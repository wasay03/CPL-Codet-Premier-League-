import { Navigate, Outlet, createBrowserRouter, useLocation, type RouteObject } from "react-router-dom";
import { Layout } from "./components/Layout";
import { useSession } from "./lib/session";
import { CURRENT, isFootball } from "./lib/league";
import { HistoryPage } from "./pages/History";
import { LeaguePickerPage, LegacyRedirect } from "./pages/LeaguePicker";
import { LoginPage } from "./pages/Login";
import { PlayersPage } from "./pages/Players";
import { ProfilePage } from "./pages/Profile";
import { RegisterPage } from "./pages/Register";
import { RegistrationsPage } from "./pages/Registrations";
import { ResultsPage } from "./pages/Results";
import { RoomPage } from "./pages/Room";
import { RulesPage } from "./pages/Rules";
import { TeamDetailPage, TeamsPage } from "./pages/Teams";
import { UsersPage } from "./pages/Users";

function RequireAuth() {
  const me = useSession((s) => s.me);
  const token = useSession((s) => s.token);
  const loc = useLocation();
  if (!token || !me) return <Navigate to="/login" replace />;
  if (me.must_change_password && loc.pathname !== "/profile") return <Navigate to="/profile" replace />;
  return <Outlet />;
}

function RequireAdmin() {
  const role = useSession((s) => s.me?.role);
  return role === "admin" ? <Outlet /> : <Navigate to="/room" replace />;
}

/** The app for one league, served under /{league} (e.g. /football/room). */
function leagueRoutes(): RouteObject[] {
  const football = isFootball();
  return [
  { path: "/login", element: <LoginPage /> },
  // Public sign-up form (football): no login needed.
  ...(football ? [{ path: "/register", element: <RegisterPage /> }] : []),
  {
    element: <RequireAuth />,
    children: [
      {
        element: <Layout />,
        children: [
          { path: "/room", element: <RoomPage /> },
          { path: "/teams", element: <TeamsPage /> },
          { path: "/teams/:id", element: <TeamDetailPage /> },
          { path: "/players", element: <PlayersPage /> },
          { path: "/history", element: <HistoryPage /> },
          { path: "/results", element: <ResultsPage /> },
          { path: "/profile", element: <ProfilePage /> },
          {
            element: <RequireAdmin />,
            children: [
              ...(football ? [{ path: "/admin/registrations", element: <RegistrationsPage /> }] : []),
              { path: "/admin/rules", element: <RulesPage /> },
              { path: "/admin/users", element: <UsersPage /> },
            ],
          },
        ],
      },
    ],
  },
  { path: "*", element: <Navigate to="/room" replace /> },
  ];
}

/** Inside a league: its app under the /{league} basename. Elsewhere: the league picker. */
export function createRouter() {
  if (CURRENT) return createBrowserRouter(leagueRoutes(), { basename: `/${CURRENT.key}` });
  return createBrowserRouter([
      { path: "/", element: <LeaguePickerPage /> },
      // Links from before leagues existed (/room, /login, ...) were all cricket.
      { path: "*", element: <LegacyRedirect /> },
  ]);
}
