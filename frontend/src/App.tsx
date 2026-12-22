import { Route, Routes } from "react-router-dom";

import { RequireOfficial } from "./auth";
import Layout from "./components/Layout";
import Home from "./pages/Home";
import Login from "./pages/Login";
import NotFound from "./pages/NotFound";
import Placeholder from "./pages/Placeholder";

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
              <Placeholder title="Overview" />
            </RequireOfficial>
          }
        />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
