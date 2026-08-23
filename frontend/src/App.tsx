import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import { LoadingBlock } from "./components/ui";

const Overview = lazy(() => import("./pages/Overview"));
const Facilities = lazy(() => import("./pages/Facilities"));
const AlertsPage = lazy(() => import("./pages/Alerts"));
const Redistribution = lazy(() => import("./pages/Redistribution"));
const Federation = lazy(() => import("./pages/Federation"));

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route
          path="/"
          element={
            <Suspense fallback={<LoadingBlock />}>
              <Overview />
            </Suspense>
          }
        />
        <Route
          path="/facilities"
          element={
            <Suspense fallback={<LoadingBlock />}>
              <Facilities />
            </Suspense>
          }
        />
        <Route
          path="/alerts"
          element={
            <Suspense fallback={<LoadingBlock />}>
              <AlertsPage />
            </Suspense>
          }
        />
        <Route
          path="/redistribution"
          element={
            <Suspense fallback={<LoadingBlock />}>
              <Redistribution />
            </Suspense>
          }
        />
        <Route
          path="/federation"
          element={
            <Suspense fallback={<LoadingBlock />}>
              <Federation />
            </Suspense>
          }
        />
      </Route>
    </Routes>
  );
}
