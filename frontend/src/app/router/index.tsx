import { Routes, Route } from "react-router-dom";
import { ROUTES, type AppRoute } from "./route-manifest";
import { renderRoute } from "./route-elements";

const renderRouteElement = (route: AppRoute) => (
  <Route key={route.key} path={route.path || undefined} element={renderRoute(route)} />
);

export function AppRouter() {
  return (
    <Routes>
      {ROUTES.filter((r) => !r.parent).map((route) =>
        route.kind === "layout" ? (
          <Route key={route.key} element={renderRoute(route)}>
            {ROUTES.filter((c) => c.parent === route.key).map(renderRouteElement)}
          </Route>
        ) : renderRouteElement(route)
      )}
    </Routes>
  );
}
