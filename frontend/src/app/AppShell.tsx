import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, Outlet, useNavigate } from "react-router-dom";

import { signOut } from "../api/auth";
import { SIGN_IN_PATH } from "../api/client";
import { BudgetIndicator } from "../routes/BudgetIndicator";

export function AppShell() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const leave = useMutation({
    mutationFn: signOut,
    onSuccess: async () => {
      client.clear();
      await navigate(SIGN_IN_PATH);
    },
  });

  return (
    <>
      <div className="shell-bar">
        <nav aria-label="Main" className="shell-nav">
          <Link to="/">Home</Link>
          <Link to="/opportunities">Opportunities</Link>
          <Link to="/applications">Applications</Link>
          <Link to="/actions">Actions</Link>
          <Link to="/contacts">Contacts</Link>
          <Link to="/companies">Companies</Link>
          <Link to="/review">Review</Link>
          <Link to="/skills">Skills</Link>
          <Link to="/claims">Evidence</Link>
          <Link to="/resumes">Resumes</Link>
          <Link to="/lanes">Lanes</Link>
          <Link to="/profile">Profile</Link>
          <Link to="/rules">Rules</Link>
          <Link to="/settings">Settings</Link>
        </nav>
        <div className="shell-tools">
          <div className="shell-budget">
            <BudgetIndicator />
          </div>
          <button
            type="button"
            className="shell-signout"
            disabled={leave.isPending}
            onClick={() => {
              leave.mutate();
            }}
          >
            Sign out
          </button>
        </div>
      </div>
      <main className="shell-main">
        <Outlet />
      </main>
    </>
  );
}
