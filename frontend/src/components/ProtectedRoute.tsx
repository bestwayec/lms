import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '../auth/authState';
import { loginRedirectFor } from '../lib/safeNext';
import SessionLoading from './SessionLoading';

export default function ProtectedRoute() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <SessionLoading />;
  // Keep the deep link (e.g. a Telegram /tests/42 or /groups/7 link) so login
  // returns the visitor to the page they opened.
  if (!user) return <Navigate to={loginRedirectFor(location.pathname, location.search, location.hash)} replace />;
  return <Outlet />;
}
