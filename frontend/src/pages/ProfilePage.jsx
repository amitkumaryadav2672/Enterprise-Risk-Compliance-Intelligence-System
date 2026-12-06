import { useState } from "react";
import { User, Lock, CheckCircle2, AlertCircle, Eye, EyeOff, LogOut } from "lucide-react";
import { changePassword, updateProfile } from "../services/api";

export default function ProfilePage({ user, onUserUpdated, onLogout }) {
  const [name, setName] = useState(user?.name || "");
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileMsg, setProfileMsg] = useState("");
  const [profileErr, setProfileErr] = useState("");

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");
  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [savingPw, setSavingPw] = useState(false);
  const [pwMsg, setPwMsg] = useState("");
  const [pwErr, setPwErr] = useState("");

  const handleProfileSave = async (event) => {
    event.preventDefault();
    setProfileMsg("");
    setProfileErr("");
    setSavingProfile(true);
    try {
      const updated = await updateProfile(name.trim());
      onUserUpdated(updated);
      setProfileMsg("Profile updated successfully.");
    } catch (err) {
      setProfileErr(err.message);
    } finally {
      setSavingProfile(false);
    }
  };

  const handlePasswordChange = async (event) => {
    event.preventDefault();
    setPwMsg("");
    setPwErr("");
    if (newPassword !== confirmNewPassword) {
      setPwErr("New password and confirmation do not match.");
      return;
    }
    setSavingPw(true);
    try {
      const res = await changePassword({
        currentPassword,
        newPassword,
        confirmNewPassword,
      });
      onUserUpdated(res.user);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmNewPassword("");
      setPwMsg("Password updated and session rotated securely.");
    } catch (err) {
      setPwErr(err.message);
    } finally {
      setSavingPw(false);
    }
  };

  return (
    <div className="grid-2">
      <div className="card">
        <div className="card-header">
          <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <User size={17} /> Account Profile
          </h2>
          <span className="badge badge-info">{user?.role || "consultant"}</span>
        </div>

        {profileErr && (
          <div className="banner banner-error">
            <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
            <span>{profileErr}</span>
          </div>
        )}
        {profileMsg && (
          <div className="banner banner-success">
            <CheckCircle2 size={16} style={{ flexShrink: 0, marginTop: 1 }} />
            <span>{profileMsg}</span>
          </div>
        )}

        <form onSubmit={handleProfileSave} style={{ display: "grid", gap: 14 }}>
          <div>
            <label
              htmlFor="profile-name"
              style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 6 }}
            >
              Full Name
            </label>
            <input
              id="profile-name"
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
          </div>

          <div>
            <label
              htmlFor="profile-email"
              style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 6 }}
            >
              Email Address
            </label>
            <input
              id="profile-email"
              className="input"
              value={user?.email || ""}
              disabled
            />
          </div>

          <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
            Member since:{" "}
            {user?.created_at ? new Date(user.created_at).toLocaleDateString() : "Active session"}
          </div>

          <div style={{ display: "flex", gap: 10, justifyContent: "space-between", flexWrap: "wrap" }}>
            <button type="submit" className="btn btn-primary" disabled={savingProfile}>
              {savingProfile ? "Saving..." : "Save Profile"}
            </button>
            <button type="button" className="btn btn-danger" onClick={onLogout}>
              <LogOut size={15} /> Sign Out
            </button>
          </div>
        </form>
      </div>

      <div className="card">
        <div className="card-header">
          <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Lock size={17} /> Security &amp; Password
          </h2>
          <span className="badge badge-low">HttpOnly Cookie + CSRF</span>
        </div>

        {pwErr && (
          <div className="banner banner-error">
            <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
            <span>{pwErr}</span>
          </div>
        )}
        {pwMsg && (
          <div className="banner banner-success">
            <CheckCircle2 size={16} style={{ flexShrink: 0, marginTop: 1 }} />
            <span>{pwMsg}</span>
          </div>
        )}

        <form onSubmit={handlePasswordChange} style={{ display: "grid", gap: 14 }}>
          <div>
            <label
              htmlFor="pw-current"
              style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 6 }}
            >
              Current Password
            </label>
            <div style={{ position: "relative" }}>
              <input
                id="pw-current"
                type={showCurrent ? "text" : "password"}
                className="input"
                style={{ paddingRight: 40 }}
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                required
              />
              <button
                type="button"
                aria-label="Toggle current password"
                onClick={() => setShowCurrent((p) => !p)}
                style={{
                  position: "absolute",
                  right: 8,
                  top: "50%",
                  transform: "translateY(-50%)",
                  background: "none",
                  border: "none",
                  color: "var(--text-muted)",
                  cursor: "pointer",
                }}
              >
                {showCurrent ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </div>

          <div>
            <label
              htmlFor="pw-new"
              style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 6 }}
            >
              New Password
            </label>
            <div style={{ position: "relative" }}>
              <input
                id="pw-new"
                type={showNew ? "text" : "password"}
                className="input"
                style={{ paddingRight: 40 }}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                required
              />
              <button
                type="button"
                aria-label="Toggle new password"
                onClick={() => setShowNew((p) => !p)}
                style={{
                  position: "absolute",
                  right: 8,
                  top: "50%",
                  transform: "translateY(-50%)",
                  background: "none",
                  border: "none",
                  color: "var(--text-muted)",
                  cursor: "pointer",
                }}
              >
                {showNew ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </div>

          <div>
            <label
              htmlFor="pw-confirm"
              style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 6 }}
            >
              Confirm New Password
            </label>
            <input
              id="pw-confirm"
              type={showNew ? "text" : "password"}
              className="input"
              value={confirmNewPassword}
              onChange={(e) => setConfirmNewPassword(e.target.value)}
              required
            />
          </div>

          <button type="submit" className="btn btn-primary" disabled={savingPw}>
            {savingPw ? "Updating Password..." : "Update Password"}
          </button>
        </form>
      </div>
    </div>
  );
}
