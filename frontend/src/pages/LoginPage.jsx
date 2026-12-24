import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { ArrowRight, ClipboardList, FileCheck2, LoaderCircle, LockKeyhole, ShieldCheck, Workflow } from "lucide-react";
import { getErrorMessage } from "../lib/api";
import { LOGIN } from "../constants/testIds/auth";
import { useAuth } from "../auth/AuthContext";
import { classifySignInFailure, consumeSessionExpiredNotice } from "../auth/welcomeState";
import BrandMark from "../components/BrandMark";
import ActionButton from "../components/ui/ActionButton";

const WORKFLOW_STEPS = [
  { label: "Referral intake", detail: "Capture source information", icon: ClipboardList },
  { label: "Structured information", detail: "Organize documented fields", icon: FileCheck2 },
  { label: "Clinician review", detail: "Verify and approve", icon: ShieldCheck },
  { label: "Handover coordination", detail: "Track acknowledgement", icon: Workflow },
];

function WorkflowPreview() {
  return (
    <section className="welcome-workflow" aria-labelledby="workflow-heading">
      <div className="welcome-workflow__heading">
        <span className="welcome-workflow__eyebrow" id="workflow-heading">One continuous handover workflow</span>
        <span className="welcome-workflow__tag">AI assistance is optional</span>
      </div>
      <div className="welcome-workflow__steps">
        {WORKFLOW_STEPS.map((step, index) => (
          <div className={`welcome-workflow__step${index === 2 ? " welcome-workflow__step--review" : ""}`} key={step.label}>
            <span className="welcome-workflow__step-index">0{index + 1}</span>
            <span className="welcome-workflow__step-icon"><step.icon aria-hidden="true" /></span>
            <span className="welcome-workflow__step-copy"><strong>{step.label}</strong><small>{step.detail}</small></span>
            {index < WORKFLOW_STEPS.length - 1 && <span className="welcome-workflow__connector" aria-hidden="true" />}
          </div>
        ))}
      </div>
    </section>
  );
}

export default function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { signIn } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [demoMode, setDemoMode] = useState(false);
  const [sessionNotice, setSessionNotice] = useState("");
  const usernameRef = useRef(null);

  useEffect(() => {
    setSessionNotice(consumeSessionExpiredNotice());
  }, []);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    if (!username.trim() || !password) {
      setError("Enter your username and password to continue.");
      return;
    }
    setLoading(true);
    try {
      await signIn(username.trim(), password);
      const destination = location.state?.from?.pathname || "/app";
      navigate(destination.startsWith("/app") ? destination : "/app", { replace: true });
    } catch (err) {
      const failureKind = classifySignInFailure(err);
      if (failureKind === "unavailable") {
        setError("ClinBridge could not reach the authentication service. Check your connection and try again.");
      } else if (failureKind === "credentials") {
        setError("Sign-in was not successful. Check your username and password, then try again.");
      } else if (failureKind === "session") {
        setError("Your credentials were accepted, but ClinBridge could not verify your session. Try again. Your sign-in attempt was not completed.");
      } else {
        setError(getErrorMessage(err, "Sign-in could not be completed. Try again."));
      }
    } finally {
      setLoading(false);
    }
  };

  const prepareDemoAccess = () => {
    setDemoMode(true);
    setError("");
    usernameRef.current?.focus();
  };

  return (
    <main className="welcome-page">
      <section className="welcome-story" aria-labelledby="welcome-title">
        <div className="welcome-story__topline">
          <BrandMark />
          <span className="welcome-story__edition">Clinical referral coordination</span>
        </div>

        <div className="welcome-story__content">
          <div className="welcome-kicker"><span /> CLINICAL HANDOVER WORKSPACE</div>
          <h1 id="welcome-title">From referral note to <em>reviewed handover.</em></h1>
          <p className="welcome-story__summary">
            ClinBridge organizes referral information, surfaces what needs attention, and keeps clinician review connected to handover coordination.
          </p>
          <WorkflowPreview />
        </div>

        <footer className="welcome-story__footer">
          <ShieldCheck aria-hidden="true" />
          <span><strong>Clinician oversight is built in.</strong> AI may organize documentation; it does not diagnose or recommend treatment.</span>
        </footer>
      </section>

      <section className="welcome-access" aria-labelledby="sign-in-title">
        <div className="welcome-access__mobile-brand"><BrandMark compact /></div>
        <div className="login-panel">
          <div className="login-panel__intro">
            <div className="login-panel__overline">WORKSPACE ACCESS <span>•</span> SECURE SIGN-IN</div>
            <h2 id="sign-in-title">Sign in to continue</h2>
            <p>Use the account provided by your organization.</p>
          </div>

          {sessionNotice && <div className="cb-alert cb-alert--notice" role="status">{sessionNotice}</div>}

          <form onSubmit={handleSubmit} className="login-form" noValidate aria-busy={loading}>
            <div className="cb-field">
              <label htmlFor="username">Username</label>
              <input
                ref={usernameRef}
                id="username"
                data-testid={LOGIN.emailInput}
                type="text"
                autoComplete="username"
                autoCapitalize="none"
                aria-describedby={demoMode ? "demo-account-hint" : undefined}
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                placeholder="Enter your username"
                disabled={loading}
              />
              {demoMode && <p className="cb-field__helper" id="demo-account-hint">Enter the credentials supplied for your authorized demo account.</p>}
            </div>
            <div className="cb-field">
              <div className="cb-field__label-row">
                <label htmlFor="password">Password</label>
                <span><LockKeyhole aria-hidden="true" /> Protected sign-in</span>
              </div>
              <input
                id="password"
                data-testid={LOGIN.passwordInput}
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder="Enter your password"
                disabled={loading}
              />
            </div>

            {error && <div className="cb-alert cb-alert--error" role="alert"><strong>Sign-in issue</strong><span>{error}</span></div>}

            <ActionButton
              type="submit"
              data-testid={LOGIN.submitButton}
              disabled={loading}
              className="login-form__submit"
            >
              {loading ? <><LoaderCircle className="animate-spin" aria-hidden="true" /> Signing in…</> : <>Sign in <ArrowRight aria-hidden="true" /></>}
            </ActionButton>
          </form>

          <div className="demo-access">
            <div className="demo-access__heading">
              <span className="demo-access__icon"><Workflow aria-hidden="true" /></span>
              <span><small>DEMO ENVIRONMENT</small><strong>Explore the synthetic workflow</strong></span>
            </div>
            <p className="demo-access__description">Run deterministic scenarios with synthetic referral information. No real patient information or external AI provider is used for the core demo.</p>
            <div className="demo-access__footer">
              <span className="demo-access__authorization"><LockKeyhole aria-hidden="true" /> Demo access is enforced by the server.</span>
              <ActionButton type="button" variant="secondary" onClick={prepareDemoAccess} disabled={loading}>
                Show demo sign-in instructions <ArrowRight aria-hidden="true" />
              </ActionButton>
            </div>
          </div>

        </div>

        <footer className="welcome-access__footer">ClinBridge · Intelligent Clinical Handover &amp; Referral Coordination</footer>
      </section>
    </main>
  );
}
