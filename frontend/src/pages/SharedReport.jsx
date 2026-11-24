import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";

import Navbar from "../components/layout/Navbar";
import Footer from "../components/layout/Footer";
import Dashboard from "./Dashboard";
import { getShared } from "../services/analysisService";

import "../styles/report.css";

// A read-only report opened from a shared link. Anyone can open it;
// no account is needed.
function SharedReport() {
  const { token } = useParams();
  const [analysis, setAnalysis] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;

    getShared(token)
      .then((data) => {
        if (!cancelled) setAnalysis(data);
      })
      .catch((problem) => {
        if (!cancelled) {
          setError(problem?.message || "This shared report could not be opened.");
        }
      });

    return () => {
      cancelled = true;
    };
  }, [token]);

  if (analysis) {
    return <Dashboard sharedData={analysis} />;
  }

  return (
    <>
      <Navbar />
      <main className="rc-page">
        <div className="rc-wrap" style={{ maxWidth: 640, margin: "0 auto", padding: "0 16px" }}>
          <div className="rc-card" style={{ padding: 28, textAlign: "center" }}>
            {error ? (
              <>
                <h1 style={{ fontSize: 24, marginTop: 0 }}>Report not available</h1>
                <p>{error}</p>
                <p>
                  The link may have been switched off by its owner, or the
                  app that created it is not reachable from here.
                </p>
                <Link className="rc-button rc-button-primary" to="/">
                  About ResearchClaimAI
                </Link>
              </>
            ) : (
              <p>Loading the shared report…</p>
            )}
          </div>
        </div>
      </main>
      <Footer />
    </>
  );
}

export default SharedReport;
