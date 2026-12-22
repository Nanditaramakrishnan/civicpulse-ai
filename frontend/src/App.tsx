import { Route, Routes } from "react-router-dom";

import { RequireOfficial } from "./auth";
import Layout from "./components/Layout";
import Home from "./pages/Home";
import Login from "./pages/Login";
import NotFound from "./pages/NotFound";
import Overview from "./pages/Overview";
import Placeholder from "./pages/Placeholder";
import SurveyDetail from "./pages/SurveyDetail";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="login" element={<Login />} />
        <Route path="evaluation" element={<Placeholder title="Evaluation" />} />
        <Route
          path="overview"
          element={
            <RequireOfficial>
              <Overview />
            </RequireOfficial>
          }
        />
        <Route
          path="surveys/:id"
          element={
            <RequireOfficial>
              <SurveyDetail />
            </RequireOfficial>
          }
        />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
