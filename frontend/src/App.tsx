import { lazy, Suspense, useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation, useParams, useSearchParams } from 'react-router-dom';
import { AuthProvider } from './auth/AuthContext';
import { useAuth } from './auth/authState';
import ProtectedRoute from './components/ProtectedRoute';
import AdminRoute from './components/AdminRoute';
import ParentRoute from './components/ParentRoute';
import TeacherRoute from './components/TeacherRoute';
import NotForAdminRoute from './components/NotForAdminRoute';
import type { ComponentType } from 'react';

import { isFeatureEnabled } from './lib/featureFlags';

// Keep the public/auth shell small. Feature pages load only when visited,
// avoiding a full LMS bundle on the landing page.
const lazyPage = (load: () => Promise<{ default: ComponentType }>) => lazy(load);
const Analytics = lazyPage(() => import('./pages/Analytics'));
const Arena = lazyPage(() => import('./pages/Arena'));
const DashboardRouter = lazy(() => import('./pages/DashboardRouter'));
const DuelRoom = lazyPage(() => import('./pages/DuelRoom'));
const EssayLeaderboard = lazyPage(() => import('./pages/EssayLeaderboard'));
const EssayResult = lazyPage(() => import('./pages/EssayResult'));
const EssayTeacherQueue = lazyPage(() => import('./pages/EssayTeacherQueue'));
const EssayTeacherReview = lazyPage(() => import('./pages/EssayTeacherReview'));
const EssayTopics = lazyPage(() => import('./pages/EssayTopics'));
const EssayWrite = lazyPage(() => import('./pages/EssayWrite'));
const EssayStudio = lazyPage(() => import('./pages/EssayStudio'));
const EssayNew = lazyPage(() => import('./pages/EssayNew'));
const EssayUpload = lazyPage(() => import('./pages/EssayUpload'));
const Games = lazyPage(() => import('./pages/Games'));
const PlayGame = lazyPage(() => import('./pages/PlayGame'));
const Groups = lazyPage(() => import('./pages/Groups'));
const GroupsRouter = lazyPage(() => import('./pages/GroupsRouter'));
const Imports = lazyPage(() => import('./pages/Imports'));
const Landing = lazyPage(() => import('./pages/Landing'));
const Layout = lazyPage(() => import('./components/Layout'));
const Login = lazyPage(() => import('./pages/Login'));
const MySubscription = lazyPage(() => import('./pages/MySubscription'));
const MyHomework = lazyPage(() => import('./pages/MyHomework'));
const Onboarding = lazyPage(() => import('./pages/Onboarding'));
const PanelDashboard = lazyPage(() => import('./pages/PanelDashboard'));
const PanelQuestions = lazyPage(() => import('./pages/PanelQuestions'));
const PanelTestAttempts = lazyPage(() => import('./pages/PanelTestAttempts'));
const PanelTestForm = lazyPage(() => import('./pages/PanelTestForm'));
const PanelTests = lazyPage(() => import('./pages/PanelTests'));
const PanelTopics = lazyPage(() => import('./pages/PanelTopics'));
const PanelFeedback = lazyPage(() => import('./pages/PanelFeedback'));
const PanelTuition = lazyPage(() => import('./pages/PanelTuition'));
const PanelBilling = lazyPage(() => import('./pages/PanelBilling'));
const PanelUsers = lazyPage(() => import('./pages/PanelUsers'));
const ParentPortal = lazyPage(() => import('./pages/ParentPortal'));
const PasswordReset = lazyPage(() => import('./pages/PasswordReset'));
const PasswordResetConfirm = lazyPage(() => import('./pages/PasswordResetConfirm'));
const MyCertificates = lazyPage(() => import('./pages/MyCertificates'));
const Plans = lazyPage(() => import('./pages/Plans'));
const PublicPlans = lazyPage(() => import('./pages/PublicPlans'));
const TopicsShell = lazyPage(() => import('./pages/TopicsShell'));
const LiveShell = lazyPage(() => import('./pages/LiveShell'));
const LiveHostConsole = lazyPage(() => import('./pages/LiveHostConsole'));
const Profile = lazyPage(() => import('./pages/Profile'));
const Register = lazyPage(() => import('./pages/Register'));
const Results = lazyPage(() => import('./pages/Results'));
const LearningPath = lazyPage(() => import('./pages/LearningPath'));
const Subscribe = lazyPage(() => import('./pages/Subscribe'));
const TakeTest = lazyPage(() => import('./pages/TakeTest'));
const TeacherDashboard = lazyPage(() => import('./pages/TeacherDashboard'));
const TestDetail = lazyPage(() => import('./pages/TestDetail'));
const TeacherGradebook = lazyPage(() => import('./pages/TeacherGradebook'));
const Tests = lazyPage(() => import('./pages/Tests'));
const SmartTestCreate = lazyPage(() => import('./pages/SmartTestCreate'));
const Tma = lazyPage(() => import('./pages/Tma'));

// Start downloading the entry route's chunk while /api/auth/me is in flight,
// instead of after it (the lazy route otherwise waits for auth to resolve).
// Dynamic imports share one module record, so React.lazy reuses this fetch.
const ROUTE_PRELOADS: [RegExp, () => Promise<unknown>][] = [
  [/^\/$/, () => import('./pages/Landing')],
  [/^\/dashboard(\/|$)/, () => Promise.all([import('./components/Layout'), import('./pages/DashboardRouter')])],
  [/^\/tma(\/|$)/, () => import('./pages/Tma')],
];
if (typeof window !== 'undefined') {
  const match = ROUTE_PRELOADS.find(([pattern]) => pattern.test(window.location.pathname));
  if (match) void match[1]().catch(() => undefined);
}
const Tournaments = lazyPage(() => import('./pages/Tournaments'));
const TournamentLive = lazyPage(() => import('./pages/TournamentLive'));
const EnterpriseDashboard = lazyPage(() => import('./pages/EnterpriseDashboard'));
const VerifyCertificate = lazyPage(() => import('./pages/VerifyCertificate'));
const ScanOMR = lazyPage(() => import('./pages/ScanOMR'));
const TitulScanner = lazyPage(() => import('./pages/TitulScanner'));
const SpeakingTopics = lazyPage(() => import('./pages/SpeakingTopics'));
const SpeakingPractice = lazyPage(() => import('./pages/SpeakingPractice'));
const SpeakingResult = lazyPage(() => import('./pages/SpeakingResult'));
const EnglishCenter = lazyPage(() => import('./pages/EnglishCenter'));
// Unified 1PL RASH subject hub (uzbek, chemistry, biology, law) — config lives in lib/subjectConfig.ts.
const SubjectHub = lazy(() => import('./pages/SubjectHub'));
const TeacherEnglishWorkspace = lazyPage(() => import('./pages/TeacherEnglishWorkspace'));
const VocabularyStudio = lazyPage(() => import('./pages/VocabularyStudio'));
const GrammarStudio = lazyPage(() => import('./pages/GrammarStudio'));
const TeacherAiConverter = lazyPage(() => import('./pages/TeacherAiConverter'));
const TeacherFinanceDashboard = lazyPage(() => import('./pages/TeacherFinanceDashboard'));
const TeacherVocabGenerator = lazyPage(() => import('./pages/TeacherVocabGenerator'));
const EnglishExamInterface = lazyPage(() => import('./pages/tests/EnglishExamInterface'));
const TmaRashResult = lazyPage(() => import('./pages/tma/RashResult'));
const JoinGroup = lazyPage(() => import('./pages/JoinGroup'));
const ReferralRedirect = lazyPage(() => import('./pages/ReferralRedirect'));
const TeacherStudio = lazyPage(() => import('./pages/TeacherStudio'));
const TeacherTitul = lazyPage(() => import('./pages/TeacherTitul'));
const TeacherStudioEditor = lazyPage(() => import('./pages/TeacherStudioEditor'));
const TeacherStudioResults = lazyPage(() => import('./pages/TeacherStudioResults'));
const PanelBranches = lazyPage(() => import('./pages/PanelBranches'));
const PanelResources = lazyPage(() => import('./pages/PanelResources'));
const PanelResults = lazyPage(() => import('./pages/PanelResults'));
const PanelTeachers = lazyPage(() => import('./pages/PanelTeachers'));
const PanelRashAdmin = lazyPage(() => import('./pages/PanelRashAdmin'));
const PanelSettings = lazyPage(() => import('./pages/PanelSettings'));
const AdminCommandShell = lazyPage(() => import('./components/panel/AdminCommandShell'));
const RashBuilderPage = lazyPage(() => import('./pages/RashBuilderPage'));
const StudentGroupDetail = lazyPage(() => import('./pages/StudentGroupDetail'));

const AuthModal = lazyPage(() => import('./components/AuthModal'));
import ErrorBoundary from './components/ErrorBoundary';
import { useLang } from './i18n/LangContext';
import { ToastProvider } from './context/ToastContext';
import { resolveRouteTitle } from './lib/routeTitle';

export default function App() {
  return (
    <AuthProvider>
      <ToastProvider>
        <BrowserRouter>
          <ScrollTop />
          <AnimatedRoutes />
          <DeferredAuthModal />
        </BrowserRouter>
      </ToastProvider>
    </AuthProvider>
  );
}

function DeferredAuthModal() {
  const { isAuthModalOpen } = useAuth();
  const [hasOpened, setHasOpened] = useState(isAuthModalOpen);
  if (isAuthModalOpen && !hasOpened) setHasOpened(true);
  return hasOpened && <Suspense fallback={null}><AuthModal /></Suspense>;
}

function RouteLoadingFallback() {
  const { t } = useLang();
  return (
    <div className="gx-route-loading" role="status">{t('route_loading', 'Yuklanmoqda...')}</div>
  );
}

/** Remounts the route tree on every navigation so .page-enter replays. */
function AnimatedRoutes() {
  const { pathname } = useLocation();
  return (
    <div key={pathname} className="page-enter">
      {/* Last-resort boundary: any page crash (or a stale lazy chunk after a
          deploy) shows a recoverable screen instead of a blank page. The
          keyed parent remounts it on navigation, which resets it. */}
      <ErrorBoundary backTo="/" backKey="error_boundary_home">
      <Suspense fallback={<RouteLoadingFallback />}>
        <Routes>
        {/* Public */}
        <Route path="/" element={<Landing />} />
        <Route element={<NotForAdminRoute />}>
          <Route path="/pricing" element={<PublicPlans />} />
        </Route>
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/join" element={<JoinGroup />} />
        <Route path="/join/:token" element={<JoinGroup />} />
        <Route path="/r/:code" element={<ReferralRedirect />} />
        <Route path="/password-reset" element={<PasswordReset />} />
        <Route path="/password-reset/confirm/:uid/:token" element={<PasswordResetConfirm />} />
        {/* Old Django emailed link shape → SPA confirm */}
        <Route path="/password-reset/:uid/:token" element={<PasswordResetConfirm />} />
        <Route path="/password-reset/done" element={<Navigate to="/password-reset" replace />} />
        <Route path="/password-reset/complete" element={<Navigate to="/login" replace />} />
        {/* Telegram Mini App shell (bot web_app button points at /tma/) */}
        <Route path="/tma" element={<ErrorBoundary backTo="/tma" backKey="error_boundary_home"><Tma /></ErrorBoundary>} />
        <Route path="/tma/" element={<ErrorBoundary backTo="/tma" backKey="error_boundary_home"><Tma /></ErrorBoundary>} />
          <Route path="/verify" element={<VerifyCertificate />} />
          <Route path="/verify/:number" element={<VerifyCertificate />} />
          {/* Legacy Django URL parity: /certificates/verify/<number>/ */}
          <Route path="/certificates/verify/:number" element={<VerifyCertificate />} />

        <Route element={<ProtectedRoute />}>
          <Route path="/tma/exam/:attemptId" element={<EnglishExamInterface />} />
          <Route path="/tma/results/:id" element={<TmaRashResult />} />
          {/* Authentic Cambridge CD-IELTS / BMB CBT Kiosk Mode (distraction-free 100vw x 100vh) */}
          <Route
            path="/english-exam/:attemptId"
            element={
              <ErrorBoundary titleKey="error_boundary_exam_title">
                <EnglishExamInterface />
              </ErrorBoundary>
            }
          />
          <Route path="/onboarding" element={<Onboarding />} />
          <Route element={<Layout />}>
            {/* Ratings live inside the app shell so the sidebar/topbar
                (and the way back) never disappear. The API already
                requires auth, so a shell-less public route only 401'd. */}
            <Route path="/essay-leaderboard" element={<EssayLeaderboard />} />
            <Route path="/leaderboard" element={<Arena />} />
            <Route
              path="/dashboard"
              element={
                <ErrorBoundary backTo="/" backKey="error_boundary_home">
                  <DashboardRouter />
                </ErrorBoundary>
              }
            />
            <Route
              path="/dashboard/student"
              element={<ErrorBoundary backTo="/" backKey="error_boundary_home"><DashboardRouter studentView /></ErrorBoundary>}
            />
            <Route path="/groups" element={<GroupsRouter />} />
            <Route path="/groups/manage/:managedGroupId" element={<GroupsRouter />} />
            <Route path="/groups/:groupId" element={<StudentGroupDetail />} />
            <Route path="/my-homework" element={<MyHomework />} />
            <Route path="/homework" element={<Navigate to="/my-homework" replace />} />
            <Route path="/profile" element={<Profile />} />
            <Route path="/topics" element={<TopicsShell />} />
            <Route path="/live" element={<LiveShell />} />
            <Route path="/live/:pin" element={<LiveShell />} />
            <Route path="/tests" element={<Tests />} />
            <Route path="/tests/create" element={<SmartTestCreate />} />
            <Route path="/smart-test-create" element={<Navigate to="/tests/create" replace />} />
            {/* <Navigate to="/tests/:id"> does not interpolate params — it sent
                users to the literal path "/tests/:id". Keep the real id. */}
            <Route path="/tests/run/:id" element={<TestDetailRedirect />} />
            <Route path="/tests/:id" element={<TestDetail />} />
            <Route path="/tests/:id/gradebook" element={<TeacherGradebook />} />
            {/* Legacy /tests/<id>/take/ → detail (starts attempt there) */}
            <Route path="/tests/:id/take" element={<TestDetailRedirect />} />
            <Route path="/tests/take/:id" element={<TestDetailRedirect />} />
            {/* Telegram Mini App deep link (startapp=test_<id>, AuthContext) */}
            <Route path="/take-test/:id" element={<TestDetailRedirect />} />
            <Route
              path="/take/:attemptId"
              element={
                <ErrorBoundary titleKey="error_boundary_test_title">
                  <TakeTest />
                </ErrorBoundary>
              }
            />
            {/* OMR Titul Scanner — behind feature flag (unfinished) */}
            {isFeatureEnabled('omr') && (
              <>
                <Route path="/tests/scan-omr" element={<ScanOMR />} />
                <Route path="/scan-omr" element={<Navigate to="/tests/scan-omr" replace />} />
                <Route path="/titul-scanner" element={<TitulScanner />} />
              </>
            )}
            <Route path="/results" element={<Results />} />
            {/* Learning Path — behind feature flag (unfinished) */}
            {isFeatureEnabled('learningPath') && (
              <Route path="/learning" element={<LearningPath />} />
            )}
            {/* Legacy /results/<id>/ deep link */}
            <Route path="/results/:id" element={<Results />} />
            <Route path="/certificates" element={<MyCertificates />} />
            {/* AI Speaking Simulator & English Learning Center */}
            <Route path="/english" element={<EnglishCenter />} />
            <Route path="/uzbek" element={<SubjectHub />} />
            {(['chemistry', 'biology', 'law'] as const).map((subject) => (
              <Route key={subject} path={`/${subject}`} element={<SubjectHub key={subject} subject={subject} />} />
            ))}
            <Route path="/vocabulary" element={<VocabularyStudio />} />
            <Route path="/grammar" element={<GrammarStudio />} />
            <Route path="/speaking" element={<SpeakingTopics />} />
            <Route path="/speaking/practice/:topicId" element={<SpeakingPractice />} />
            <Route path="/speaking/result/:id" element={<SpeakingResult />} />
            {/* Essays */}
            <Route path="/essays" element={<EssayTopics />} />
            {/* Legacy password-gate page → topics (gate is inline in write flow) */}
            <Route path="/essays/:topicId/start" element={<Navigate to="/essays" replace />} />
            <Route
              path="/essays/write/:id"
              element={
                <ErrorBoundary titleKey="error_boundary_essay_title" backTo="/essays" backKey="error_boundary_home">
                  <EssayWrite />
                </ErrorBoundary>
              }
            />
            <Route
              path="/essays/studio"
              element={
                <ErrorBoundary titleKey="error_boundary_essay_title" backTo="/essays" backKey="error_boundary_home">
                  <EssayStudio />
                </ErrorBoundary>
              }
            />
            <Route
              path="/essays/studio/:topicId"
              element={
                <ErrorBoundary titleKey="error_boundary_essay_title" backTo="/essays" backKey="error_boundary_home">
                  <EssayStudio />
                </ErrorBoundary>
              }
            />
            <Route path="/essays/new" element={<EssayNew />} />
            <Route path="/essays/upload" element={<EssayUpload />} />
            <Route
              path="/essays/result/:id"
              element={
                <ErrorBoundary titleKey="error_boundary_essay_title" backTo="/essays" backKey="error_boundary_home">
                  <EssayResult />
                </ErrorBoundary>
              }
            />
            {/* Arena — behind feature flag (unfinished) */}
            {isFeatureEnabled('arena') && (
              <>
                <Route path="/arena" element={<Arena />} />
                <Route
                  path="/arena/:code"
                  element={
                    <ErrorBoundary titleKey="error_boundary_duel_title" backTo="/arena" backKey="error_boundary_home">
                      <DuelRoom />
                    </ErrorBoundary>
                  }
                />
              </>
            )}
            {/* Games — behind feature flag (unfinished) */}
            {isFeatureEnabled('games') && (
              <>
                <Route path="/games" element={<Games />} />
                <Route path="/games/leaderboard" element={<Navigate to="/games" replace />} />
                <Route path="/games/imlo-mina" element={<Navigate to="/games/imlo_mina" replace />} />
                <Route path="/games/gazal-puzzle" element={<Navigate to="/games/gazal_puzzle" replace />} />
                <Route path="/games/lugat-match" element={<Navigate to="/games/lugat_match" replace />} />
                <Route path="/games/:slug" element={<PlayGame />} />
              </>
            )}
            {/* Tournaments (Sunday Live League) */}
            <Route path="/tournaments" element={<Tournaments />} />
            <Route path="/tournaments/:id/live" element={<TournamentLive />} />
            <Route path="/tournaments/:id" element={<TournamentLive />} />
            {/* Enterprise (B2B SaaS Learning Centers Hub) */}
            <Route path="/enterprise" element={<EnterpriseDashboard />} />
            <Route path="/enterprise/dashboard" element={<EnterpriseDashboard />} />
            {/* Billing (legacy /subscribe/* shapes) */}
            <Route element={<NotForAdminRoute />}>
              <Route path="/plans" element={<Plans />} />
              <Route path="/premium" element={<Plans />} />
              <Route path="/subscribe" element={<SubscribeEntry />} />
              <Route path="/subscribe/my" element={<Navigate to="/my-subscription" replace />} />
              <Route path="/subscribe/success" element={<Navigate to="/my-subscription" replace />} />
              <Route path="/subscribe/cancel" element={<Navigate to="/subscribe" replace />} />
              <Route path="/subscribe/:planId/subscribe" element={<SubscribeRedirect />} />
              <Route path="/subscribe/:planId" element={<Subscribe />} />
              <Route path="/subscribe/pay" element={<Subscribe />} />
              <Route path="/checkout" element={<Subscribe />} />
            </Route>
            <Route path="/my-subscription" element={<MySubscription />} />
            {/* School */}
            <Route element={<TeacherRoute />}>
              <Route path="/teacher" element={<TeacherDashboard />} />
              <Route path="/teacher/english" element={<TeacherEnglishWorkspace />} />
              <Route path="/teacher/rash" element={<Navigate to="/teacher/studio" replace />} />
              <Route path="/teacher/rash-builder" element={<RashBuilderPage />} />
              <Route path="/teacher/rash-builder/:testId" element={<RashBuilderPage />} />
              <Route path="/teacher/studio" element={<TeacherStudio />} />
              <Route path="/teacher/tests" element={<TeacherStudio />} />
              <Route path="/teacher/titul" element={<TeacherTitul />} />
              <Route path="/teacher/live" element={<LiveHostConsole />} />
              <Route path="/teacher/studio/new" element={<TeacherStudioEditor />} />
              <Route path="/teacher/studio/:id/edit" element={<TeacherStudioEditor />} />
              <Route path="/teacher/studio/:id/results" element={<TeacherStudioResults />} />
              <Route path="/teacher/ai-converter" element={<TeacherAiConverter />} />
              <Route path="/teacher/finance" element={<TeacherFinanceDashboard />} />
              <Route path="/teacher/vocab-generator" element={<TeacherVocabGenerator />} />
              <Route path="/panel/ai-converter" element={<Navigate to="/teacher/ai-converter" replace />} />
              {/* Legacy /teacher/dashboard/ */}
              <Route path="/teacher/dashboard" element={<Navigate to="/teacher" replace />} />
              <Route path="/analytics" element={<Analytics />} />
              {/* Legacy /teacher/analytics/ */}
              <Route path="/teacher/analytics" element={<Navigate to="/analytics" replace />} />
              <Route path="/teacher/groups" element={<Groups />} />
              {/* Legacy group CRUD pages → Groups hub (modal states) */}
              <Route path="/groups/create" element={<Navigate to="/groups" replace />} />
              <Route path="/groups/:groupId/edit" element={<Navigate to="/groups" replace />} />
              <Route path="/groups/:groupId/delete" element={<Navigate to="/groups" replace />} />
              {/* Teacher essay review (parity with /essays/teacher/*) */}
              <Route path="/teacher/essays" element={<EssayTeacherQueue />} />
              <Route path="/teacher/essays/:id/review" element={<EssayTeacherReview />} />
              <Route path="/essays/teacher/queue" element={<Navigate to="/teacher/essays" replace />} />
              <Route path="/essays/teacher/:sid/review" element={<TeacherReviewRedirect />} />
              <Route path="/import" element={<Imports />} />
              <Route path="/tests/import" element={<Navigate to="/import" replace />} />
              <Route path="/attendance" element={<Navigate to="/panel" replace />} />
              {/* Legacy import pages → Imports hub */}
              <Route path="/import/students" element={<Navigate to="/import" replace />} />
              <Route path="/import/tests" element={<Navigate to="/import" replace />} />
            </Route>
            <Route element={<ParentRoute />}>
              <Route path="/parent" element={<ParentPortal />} />
            </Route>
            {/* Legacy standalone pages → SPA equivalents */}
            <Route path="/essays/submit" element={<Navigate to="/essays" replace />} />
            <Route path="/manage-teachers" element={<Navigate to="/panel/teachers" replace />} />
            {/* Panel */}
            <Route element={<AdminRoute />}>
              {/* Every /panel/* page renders inside the single Admin Command Center shell
                  (one left sidebar + top command header). */}
              <Route element={<AdminCommandShell />}>
                <Route path="/panel" element={<PanelDashboard />} />
                <Route path="/panel/settings" element={<PanelSettings />} />
                <Route path="/panel/rash" element={<Navigate to="/panel/rash-admin" replace />} />
                <Route path="/panel/rash-admin" element={<PanelRashAdmin />} />
                {/* Legacy /control-panel/* mount → /panel/* */}
                <Route path="/control-panel" element={<Navigate to="/panel" replace />} />
                <Route path="/control-panel/tests" element={<Navigate to="/panel/tests" replace />} />
                <Route path="/control-panel/tests/create" element={<Navigate to="/panel/tests/new" replace />} />
                <Route path="/control-panel/tests/:id/edit" element={<PanelTestEditRedirect />} />
                <Route path="/control-panel/tests/:id/questions" element={<PanelQuestionsRedirect />} />
                <Route path="/control-panel/essay-topics" element={<Navigate to="/panel/topics" replace />} />
                <Route path="/control-panel/essay-topics/create" element={<Navigate to="/panel/topics" replace />} />
                <Route path="/control-panel/essay-topics/:id/edit" element={<Navigate to="/panel/topics" replace />} />
                <Route path="/control-panel/users" element={<Navigate to="/panel/users" replace />} />
                <Route path="/control-panel/tuition" element={<Navigate to="/panel/tuition" replace />} />
                <Route path="/control-panel/branches" element={<Navigate to="/panel/branches" replace />} />
                <Route path="/control-panel/teachers" element={<Navigate to="/panel/teachers" replace />} />
                <Route path="/panel/tests" element={<PanelTests />} />
                <Route path="/panel/tests/new" element={<PanelTestForm />} />
                <Route path="/panel/tests/smart-create" element={<SmartTestCreate />} />
                <Route path="/panel/tests/:id/edit" element={<PanelTestForm />} />
                <Route path="/panel/tests/:id/questions" element={<PanelQuestions />} />
                <Route path="/panel/tests/:id/attempts" element={<PanelTestAttempts />} />
                <Route path="/panel/topics" element={<PanelTopics />} />
                <Route path="/panel/essays" element={<PanelTopics />} />
                <Route path="/panel/feedback" element={<PanelFeedback />} />
                <Route path="/panel/branches" element={<PanelBranches />} />
                <Route path="/panel/resources" element={<PanelResources />} />
                <Route path="/panel/teachers" element={<PanelTeachers />} />
                <Route path="/panel/groups" element={<Groups />} />
                <Route path="/panel/groups/manage/:managedGroupId" element={<Groups />} />
                <Route path="/panel/tuition" element={<PanelTuition />} />
                <Route path="/panel/billing" element={<PanelBilling />} />
                <Route path="/panel/subscriptions" element={<Navigate to="/panel/billing" replace />} />
                <Route path="/panel/results" element={<PanelResults />} />
                <Route path="/panel/users" element={<PanelUsers />} />
              </Route>
            </Route>
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
      </ErrorBoundary>
    </div>
  );
}

/** Legacy /tests/run|take/<id> shapes → /tests/<id> (keeps the real id). */
function TestDetailRedirect() {
  const { id } = useParams();
  return <Navigate to={`/tests/${id}`} replace />;
}

/** /subscribe?plan=premium → Subscribe checkout directly; plain /subscribe → Plans grid. */
function SubscribeEntry() {
  const [searchParams] = useSearchParams();
  const plan = (searchParams.get('plan') || '').trim().toLowerCase();
  if (plan === 'starter' || plan === 'start' || plan === 'pro' || plan === 'premium') {
    return <Subscribe />;
  }
  return <Plans />;
}

/** Legacy /subscribe/<id>/subscribe/ → /subscribe/<id> (param passthrough). */
function SubscribeRedirect() {
  const { planId } = useParams();
  return <Navigate to={`/subscribe/${planId}`} replace />;
}

/** Legacy /essays/teacher/<id>/review/ → /teacher/essays/<id>/review/. */
function TeacherReviewRedirect() {
  const { sid } = useParams();
  return <Navigate to={`/teacher/essays/${sid}/review`} replace />;
}

/** Legacy /control-panel/tests/<id>/* → /panel/tests/<id>/*. */
function PanelTestEditRedirect() {
  const { id } = useParams();
  return <Navigate to={`/panel/tests/${id}/edit`} replace />;
}
function PanelQuestionsRedirect() {
  const { id } = useParams();
  return <Navigate to={`/panel/tests/${id}/questions`} replace />;
}

/** New page starts at the top and keeps browser <title> aligned with the active route. */
function ScrollTop() {
  const { pathname, hash } = useLocation();
  const { t } = useLang();
  useEffect(() => {
    if (!hash) window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior });
    document.title = resolveRouteTitle(pathname, t);
    // Private routes must not inherit indexable metadata from the landing page.
    const isPublic = pathname === '/' || pathname === '/pricing';
    let robots = document.querySelector<HTMLMetaElement>('meta[name="robots"]');
    if (!robots) { robots = document.createElement('meta'); robots.name = 'robots'; document.head.appendChild(robots); }
    robots.content = isPublic ? 'index, follow' : 'noindex, follow';
    if (!isPublic) document.getElementById('seo-json-ld')?.remove();
  }, [pathname, hash, t]);
  return null;
}
