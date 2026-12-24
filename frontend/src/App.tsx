import { Route, Routes } from "react-router-dom";

import { RequireOfficial } from "./auth";
import Layout from "./components/Layout";
import Answer from "./pages/Answer";
import Evaluation from "./pages/Evaluation";
import Home from "./pages/Home";
import Login from "./pages/Login";
import NotFound from "./pages/NotFound";
import Overview from "./pages/Overview";
import SurveyDetail from "./pages/SurveyDetail";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="login" element={<Login />} />
        <Route path="evaluation" element={<Evaluation />} />
        <Route path="demo/answer" element={<Answer />} />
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
