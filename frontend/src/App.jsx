import { lazy, Suspense, useEffect, useEffectEvent, useState } from 'react'
import axios from 'axios'
import {
  Activity, Archive, ArrowLeft, ArrowRight, BriefcaseBusiness, CalendarDays, Check,
  ChevronDown, Clock3, Command, Crown, Eye, EyeOff, Fingerprint,
  ClipboardCheck, FileText, History, LayoutDashboard, LockKeyhole, LogOut, Menu, Pencil,
  Megaphone, MessageSquare, Moon, Plus, Search, Settings, ShieldCheck, Trash2,
  Sun, Users, X,
} from 'lucide-react'
import './App.css'
const ReportChart = lazy(() => import('./ReportChart.jsx'))
const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
  withCredentials: true,
  headers: { 'Content-Type': 'application/json' },
})

const roleIcons = { employee: Users, team_lead: BriefcaseBusiness, admin: ShieldCheck, ceo: Crown }
const roleCopy = {
  employee: 'Your work, attendance and team updates.',
  team_lead: 'People, delivery and team approvals.',
  admin: 'Organization and platform operations.',
  ceo: 'Company-wide decision intelligence.',
}
const navigation = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'projects', label: 'Projects', icon: BriefcaseBusiness },
  { id: 'tasks', label: 'Tasks', icon: Check },
  { id: 'interns', label: 'Interns', icon: Users },
  { id: 'meetings', label: 'Meetings', icon: CalendarDays },
  { id: 'announcements', label: 'Announcements', icon: Megaphone },
  { id: 'approvals', label: 'Approvals', icon: ClipboardCheck },
  { id: 'reports', label: 'Reports', icon: FileText },
  { id: 'attendance', label: 'Attendance', icon: Clock3 },
  { id: 'leave', label: 'Leave', icon: CalendarDays },
  { id: 'directory', label: 'Directory', icon: Users },
  { id: 'settings', label: 'Settings', icon: Settings },
]

function csrfCookie() {
  const entry = document.cookie.split('; ').find((part) => part.startsWith('deepvision_csrf='))
  return entry ? decodeURIComponent(entry.slice('deepvision_csrf='.length)) : ''
}

function errorText(error) {
  return error.response?.data?.detail || 'Request failed. Check the connection and try again.'
}

function timeText(value) {
  return value ? new Date(value).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '--'
}

function elapsedText(startedAt, endedAt) {
  const minutes = Math.max(0, Math.round((new Date(endedAt).getTime() - new Date(startedAt).getTime()) / 60000))
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`
}

function App() {
  const [theme, setTheme] = useState('dark')
  const [roles, setRoles] = useState([])
  const [role, setRole] = useState(null)
  const [stage, setStage] = useState('roles')
  const [page, setPage] = useState('overview')
  const [user, setUser] = useState(null)
  const [summary, setSummary] = useState(null)
  const [reportData, setReportData] = useState(null)
  const [attendance, setAttendance] = useState([])
  const [balances, setBalances] = useState([])
  const [leaveRequests, setLeaveRequests] = useState([])
  const [pendingLeaveRequests, setPendingLeaveRequests] = useState([])
  const [pendingTimeLogs, setPendingTimeLogs] = useState([])
  const [leaveTypes, setLeaveTypes] = useState([])
  const [directory, setDirectory] = useState([])
  const [projects, setProjects] = useState([])
  const [memberProject, setMemberProject] = useState(null)
  const [projectMembers, setProjectMembers] = useState([])
  const [projectMemberForm, setProjectMemberForm] = useState({ user_id: '', membership_role: 'member' })
  const [tasks, setTasks] = useState([])
  const [commentsTask, setCommentsTask] = useState(null)
  const [taskComments, setTaskComments] = useState([])
  const [taskCommentBody, setTaskCommentBody] = useState('')
  const [historyTask, setHistoryTask] = useState(null)
  const [taskHistory, setTaskHistory] = useState([])
  const [timeLogTask, setTimeLogTask] = useState(null)
  const [timeLogs, setTimeLogs] = useState([])
  const [timeLogForm, setTimeLogForm] = useState({ started_at: '', ended_at: '', description: '' })
  const [interns, setInterns] = useState([])
  const [meetings, setMeetings] = useState([])
  const [notesMeeting, setNotesMeeting] = useState(null)
  const [meetingNotes, setMeetingNotes] = useState([])
  const [meetingNoteBody, setMeetingNoteBody] = useState('')
  const [privateMeetingNote, setPrivateMeetingNote] = useState(false)
  const [announcements, setAnnouncements] = useState([])
  const [notifications, setNotifications] = useState([])
  const [approvals, setApprovals] = useState([])
  const [teams, setTeams] = useState([])
  const [departments, setDepartments] = useState([])
  const [shifts, setShifts] = useState([])
  const [holidays, setHolidays] = useState([])
  const [login, setLogin] = useState({ email: '', password: '', code: '' })
  const [challenge, setChallenge] = useState(null)
  const [recoveryCodes, setRecoveryCodes] = useState([])
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [loading, setLoading] = useState(false)
  const [mobileNav, setMobileNav] = useState(false)
  const [showEmployeeForm, setShowEmployeeForm] = useState(false)
  const [showProjectForm, setShowProjectForm] = useState(false)
  const [editingProjectId, setEditingProjectId] = useState(null)
  const [showTaskForm, setShowTaskForm] = useState(false)
  const [editingTaskId, setEditingTaskId] = useState(null)
  const [showInternForm, setShowInternForm] = useState(false)
  const [showMeetingForm, setShowMeetingForm] = useState(false)
  const [showAnnouncementForm, setShowAnnouncementForm] = useState(false)
  const [editingMeetingId, setEditingMeetingId] = useState(null)
  const [editingAnnouncementId, setEditingAnnouncementId] = useState(null)
  const [employeeForm, setEmployeeForm] = useState({ email: '', display_name: '', password: '', role_key: 'employee', employee_code: '' })
  const [projectForm, setProjectForm] = useState({ name: '', description: '', start_date: '', deadline: '', priority: 'medium', status: 'planned', progress: 0, department_id: '', team_id: '', client_id: '', member_ids: [] })
  const [taskForm, setTaskForm] = useState({ title: '', description: '', project_id: '', parent_task_id: '', assigned_to_id: '', due_date: '', priority: 'medium' })
  const [leaveForm, setLeaveForm] = useState({ leave_type_id: '', start_date: '', end_date: '', reason: '' })
  const [internForm, setInternForm] = useState({ email: '', display_name: '', password: '', intern_code: '', start_date: '', end_date: '', team_id: '', mentor_id: '', stipend: '' })
  const [meetingForm, setMeetingForm] = useState({ title: '', agenda: '', starts_at: '', ends_at: '', visibility: 'participants', team_id: '', location: '', join_url: '', participant_ids: [] })
  const [announcementForm, setAnnouncementForm] = useState({ title: '', body: '', scope_type: 'company', scope_id: '', publish_at: '', expires_at: '' })

  useEffect(() => { document.documentElement.dataset.theme = theme }, [theme])
  const restoreWorkspace = useEffectEvent(openWorkspace)

  useEffect(() => {
    let active = true
    async function initialize() {
      try {
        const [roleResponse] = await Promise.all([
          api.get('/api/v1/auth/roles'),
          api.get('/api/v1/auth/csrf'),
        ])
        if (!active) return
        setRoles(roleResponse.data)
        try {
          const response = await api.get('/api/v1/auth/me')
          if (active) await restoreWorkspace(response.data.user)
        } catch (sessionError) {
          if (sessionError.response?.status !== 401 && active) setError(errorText(sessionError))
        }
      } catch {
        if (active) setError('API unavailable. Start the backend and verify its PostgreSQL connection.')
      }
    }
    initialize()
    return () => { active = false }
  }, [])

  async function csrfHeaders() {
    let token = csrfCookie()
    if (!token) token = (await api.get('/api/v1/auth/csrf')).data.csrf_token
    return { 'X-CSRF-Token': token }
  }

  async function loadWorkspace(roleKey) {
    const calls = {
      summary: api.get('/api/v1/dashboard/summary'),
      directory: api.get('/api/v1/employees/directory'),
      projects: api.get('/api/v1/projects'),
      tasks: api.get('/api/v1/tasks'),
      interns: api.get('/api/v1/interns'),
      meetings: api.get('/api/v1/meetings'),
      announcements: api.get('/api/v1/announcements'),
      notifications: api.get('/api/v1/notifications'),
      approvals: api.get('/api/v1/approvals'),
      reportData: api.get('/api/v1/reports/summary'),
    }
    if (['employee', 'team_lead'].includes(roleKey)) {
      calls.attendance = api.get('/api/v1/attendance/me')
      calls.balances = api.get('/api/v1/leave/me/balances')
      calls.leaveRequests = api.get('/api/v1/leave/me/requests')
      calls.leaveTypes = api.get('/api/v1/leave/types')
    }
    if (['admin', 'team_lead'].includes(roleKey)) calls.pendingLeaveRequests = api.get('/api/v1/leave/requests/pending')
    if (['admin', 'team_lead'].includes(roleKey)) calls.pendingTimeLogs = api.get('/api/v1/time-logs/pending')
    if (['employee', 'team_lead', 'admin'].includes(roleKey)) calls.timeLogs = api.get('/api/v1/time-logs/me')
    if (roleKey === 'team_lead') calls.teams = api.get('/api/v1/organization/teams/me')
    if (['admin', 'ceo'].includes(roleKey)) {
      calls.teams = api.get('/api/v1/organization/teams')
      calls.departments = api.get('/api/v1/organization/departments')
      calls.projects = api.get('/api/v1/projects', { params: { include_archived: true } })
    }
    if (roleKey === 'admin') {
      calls.shifts = api.get('/api/v1/attendance/shifts')
      calls.holidays = api.get('/api/v1/attendance/holidays')
    }
    const keys = Object.keys(calls)
    const results = await Promise.allSettled(Object.values(calls))
    const data = Object.fromEntries(keys.map((key, index) => [key, results[index].status === 'fulfilled' ? results[index].value.data : null]))
    if (data.summary) setSummary(data.summary)
    if (data.reportData) setReportData(data.reportData)
    if (data.directory) setDirectory(data.directory)
    if (data.projects) setProjects(data.projects)
    if (data.tasks) setTasks(data.tasks)
    if (data.interns) setInterns(data.interns)
    if (data.meetings) setMeetings(data.meetings)
    if (data.announcements) setAnnouncements(data.announcements)
    if (data.notifications) setNotifications(data.notifications)
    if (data.approvals) setApprovals(data.approvals)
    if (data.attendance) setAttendance(data.attendance)
    if (data.balances) setBalances(data.balances)
    if (data.leaveRequests) setLeaveRequests(data.leaveRequests)
    if (data.leaveTypes) setLeaveTypes(data.leaveTypes)
    if (data.pendingLeaveRequests) setPendingLeaveRequests(data.pendingLeaveRequests)
    if (data.pendingTimeLogs) setPendingTimeLogs(data.pendingTimeLogs)
    if (data.timeLogs) setTimeLogs(data.timeLogs)
    if (data.teams) setTeams(data.teams)
    if (data.departments) setDepartments(data.departments)
    if (data.shifts) setShifts(data.shifts)
    if (data.holidays) setHolidays(data.holidays)
  }

  function clearWorkspaceData() {
    setPage('overview')
    setSummary(null)
    setReportData(null)
    setAttendance([])
    setBalances([])
    setLeaveRequests([])
    setPendingLeaveRequests([])
    setPendingTimeLogs([])
    setLeaveTypes([])
    setDirectory([])
    setProjects([])
    setMemberProject(null)
    setProjectMembers([])
    setTasks([])
    setCommentsTask(null)
    setTaskComments([])
    setHistoryTask(null)
    setTaskHistory([])
    setTimeLogTask(null)
    setTimeLogs([])
    setInterns([])
    setMeetings([])
    setNotesMeeting(null)
    setMeetingNotes([])
    setAnnouncements([])
    setNotifications([])
    setApprovals([])
    setTeams([])
    setDepartments([])
    setShifts([])
    setHolidays([])
    setRecoveryCodes([])
    setShowEmployeeForm(false)
    setShowProjectForm(false)
    setShowTaskForm(false)
    setShowInternForm(false)
    setShowMeetingForm(false)
    setShowAnnouncementForm(false)
    setMobileNav(false)
  }

  async function openWorkspace(authenticatedUser) {
    clearWorkspaceData()
    setUser(authenticatedUser)
    setRole(authenticatedUser.role)
    setStage('workspace')
    setError('')
    setNotice('')
    try {
      const profile = await api.get('/api/v1/employees/me')
      setTheme(profile.data.theme_preference || 'system')
    } catch { setTheme('system') }
    await loadWorkspace(authenticatedUser.role.key)
  }

  async function submitLogin(event) {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      const response = await api.post('/api/v1/auth/login', {
        email: login.email,
        password: login.password,
        selected_role: role.key,
      }, { headers: await csrfHeaders() })
      if (response.data.mfa_required) {
        setChallenge(response.data)
        setStage('mfa')
      } else {
        setRecoveryCodes(response.data.recovery_codes || [])
        await openWorkspace(response.data.user)
      }
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function submitMfa(event) {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      const response = await api.post('/api/v1/auth/mfa/verify', { code: login.code }, { headers: await csrfHeaders() })
      setRecoveryCodes(response.data.recovery_codes || [])
      await openWorkspace(response.data.user)
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function signOut() {
    try { await api.post('/api/v1/auth/logout', {}, { headers: await csrfHeaders() }) } catch { /* Clear local state when offline. */ }
    clearWorkspaceData()
    setStage('roles')
    setUser(null)
    setRole(null)
    setChallenge(null)
    setLogin({ email: '', password: '', code: '' })
    setRecoveryCodes([])
  }

  async function updateTheme(nextTheme) {
    setTheme(nextTheme)
    if (!user) return
    try { await api.patch('/api/v1/employees/me', { theme_preference: nextTheme }, { headers: await csrfHeaders() }) }
    catch { setNotice('Theme changed for this session; the profile preference could not be saved.') }
  }

  async function markAttendance(action) {
    setLoading(true)
    setError('')
    try {
      await api.post(`/api/v1/attendance/${action}`, {}, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice(action === 'check-in' ? 'Check-in recorded.' : 'Check-out recorded.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function submitLeave(event) {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      await api.post('/api/v1/leave/requests', leaveForm, { headers: await csrfHeaders() })
      setLeaveForm({ leave_type_id: '', start_date: '', end_date: '', reason: '' })
      await loadWorkspace(user.role.key)
      setNotice('Leave request submitted for approval.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function createEmployee(event) {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      await api.post('/api/v1/employees', employeeForm, { headers: await csrfHeaders() })
      setShowEmployeeForm(false)
      setEmployeeForm({ email: '', display_name: '', password: '', role_key: 'employee', employee_code: '' })
      await loadWorkspace(user.role.key)
      setNotice('Account created. Any required MFA will be enforced at first sign-in.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function saveProject(event) {
    event.preventDefault()
    setLoading(true)
    setError('')
    const wasEditing = Boolean(editingProjectId)
    try {
      const headers = await csrfHeaders()
      if (editingProjectId) {
        await api.patch(`/api/v1/projects/${editingProjectId}`, {
          name: projectForm.name,
          description: projectForm.description || null,
          department_id: projectForm.department_id || null,
          team_id: projectForm.team_id || null,
          client_id: projectForm.client_id || null,
          start_date: projectForm.start_date || null,
          deadline: projectForm.deadline || null,
          priority: projectForm.priority,
          status: projectForm.status,
          progress: Number(projectForm.progress),
        }, { headers })
      } else {
        await api.post('/api/v1/projects', {
          ...projectForm,
          start_date: projectForm.start_date || null,
          deadline: projectForm.deadline || null,
          department_id: projectForm.department_id || null,
          team_id: projectForm.team_id || null,
          client_id: projectForm.client_id || null,
          member_ids: projectForm.member_ids || [],
        }, { headers })
      }
      setShowProjectForm(false)
      setEditingProjectId(null)
      setProjectForm({ name: '', description: '', start_date: '', deadline: '', priority: 'medium', status: 'planned', progress: 0, department_id: '', team_id: '', client_id: '', member_ids: [] })
      await loadWorkspace(user.role.key)
      setNotice(wasEditing ? 'Project changes saved.' : 'Project created and saved to PostgreSQL.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function saveShift(shiftId, form) {
    setLoading(true)
    setError('')
    try {
      const body = { ...form, grace_minutes: Number(form.grace_minutes) }
      const headers = await csrfHeaders()
      if (shiftId) await api.patch(`/api/v1/attendance/shifts/${shiftId}`, body, { headers })
      else await api.post('/api/v1/attendance/shifts', body, { headers })
      await loadWorkspace(user.role.key)
      setNotice(shiftId ? 'Shift updated.' : 'Shift created.')
      return true
    } catch (requestError) { setError(errorText(requestError)); return false }
    finally { setLoading(false) }
  }

  async function toggleShift(shift) {
    setLoading(true)
    setError('')
    try {
      await api.patch(`/api/v1/attendance/shifts/${shift.id}`, { is_active: !shift.is_active }, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice(shift.is_active ? 'Shift deactivated.' : 'Shift reactivated.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function saveHoliday(holidayId, form) {
    setLoading(true)
    setError('')
    try {
      const body = { holiday_date: form.holiday_date, name: form.name }
      const headers = await csrfHeaders()
      if (holidayId) await api.patch(`/api/v1/attendance/holidays/${holidayId}`, body, { headers })
      else await api.post('/api/v1/attendance/holidays', body, { headers })
      await loadWorkspace(user.role.key)
      setNotice(holidayId ? 'Holiday updated.' : 'Holiday created.')
      return true
    } catch (requestError) { setError(errorText(requestError)); return false }
    finally { setLoading(false) }
  }

  async function toggleHoliday(holiday) {
    setLoading(true)
    setError('')
    try {
      await api.patch(`/api/v1/attendance/holidays/${holiday.id}`, { is_active: !holiday.is_active }, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice(holiday.is_active ? 'Holiday deactivated.' : 'Holiday reactivated.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function archiveProject(project) {
    setLoading(true)
    setError('')
    try {
      await api.post(`/api/v1/projects/${project.id}/archive`, {}, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice('Project archived. Its history remains stored.')
      return true
    } catch (requestError) { setError(errorText(requestError)); return false }
    finally { setLoading(false) }
  }

  async function restoreProject(project) {
    setLoading(true)
    setError('')
    try {
      await api.post(`/api/v1/projects/${project.id}/restore`, {}, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice('Project restored.')
      return true
    } catch (requestError) { setError(errorText(requestError)); return false }
    finally { setLoading(false) }
  }

  async function deleteProject(project) {
    if (!window.confirm(`Permanently delete ${project.name}?`)) return
    setLoading(true)
    setError('')
    try {
      await api.delete(`/api/v1/projects/${project.id}`, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice('Project deleted.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function requestProjectClosure(project, reason) {
    setLoading(true)
    setError('')
    try {
      await api.post(`/api/v1/projects/${project.id}/closure-request`, { reason }, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice('Project closure request sent to an Admin for review.')
      return true
    } catch (requestError) { setError(errorText(requestError)); return false }
    finally { setLoading(false) }
  }

  function openProjectEditor(project) {
    setEditingProjectId(project.id)
    setProjectForm({
      name: project.name,
      description: project.description || '',
      start_date: project.start_date || '',
      deadline: project.deadline || '',
      priority: project.priority,
      status: project.status,
      progress: Number(project.progress),
      department_id: project.department_id || '',
      team_id: project.team_id || '',
      client_id: project.client_id || '',
      member_ids: [],
    })
    setShowProjectForm(true)
  }

  async function openProjectMembers(project) {
    setMemberProject(project)
    setProjectMembers([])
    setProjectMemberForm({ user_id: '', membership_role: 'member' })
    setLoading(true)
    setError('')
    try {
      const response = await api.get(`/api/v1/projects/${project.id}/members`)
      setProjectMembers(response.data)
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function addProjectMember(event) {
    event.preventDefault()
    if (!memberProject || !projectMemberForm.user_id) return
    setLoading(true)
    setError('')
    try {
      await api.post(`/api/v1/projects/${memberProject.id}/members`, projectMemberForm, { headers: await csrfHeaders() })
      const response = await api.get(`/api/v1/projects/${memberProject.id}/members`)
      setProjectMembers(response.data)
      setProjectMemberForm({ ...projectMemberForm, user_id: '' })
      setNotice('Project member added.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function removeProjectMember(userId) {
    if (!memberProject) return false
    setLoading(true)
    setError('')
    try {
      await api.delete(`/api/v1/projects/${memberProject.id}/members/${userId}`, { headers: await csrfHeaders() })
      const response = await api.get(`/api/v1/projects/${memberProject.id}/members`)
      setProjectMembers(response.data)
      setNotice('Project member removed.')
      return true
    } catch (requestError) { setError(errorText(requestError)); return false }
    finally { setLoading(false) }
  }

  async function saveTask(event) {
    event.preventDefault()
    setLoading(true)
    setError('')
    const wasEditing = Boolean(editingTaskId)
    try {
      const headers = await csrfHeaders()
      if (editingTaskId) {
        await api.patch(`/api/v1/tasks/${editingTaskId}`, {
          title: taskForm.title,
          description: taskForm.description || null,
          assigned_to_id: taskForm.assigned_to_id || null,
          due_date: taskForm.due_date || null,
          priority: taskForm.priority,
        }, { headers })
      } else {
        await api.post('/api/v1/tasks', {
          ...taskForm,
          project_id: taskForm.project_id || null,
          parent_task_id: taskForm.parent_task_id || null,
          assigned_to_id: taskForm.assigned_to_id || null,
          due_date: taskForm.due_date || null,
        }, { headers })
      }
      setShowTaskForm(false)
      setEditingTaskId(null)
      setTaskForm({ title: '', description: '', project_id: '', parent_task_id: '', assigned_to_id: '', due_date: '', priority: 'medium' })
      await loadWorkspace(user.role.key)
      setNotice(wasEditing ? 'Task changes saved.' : 'Task created and saved to PostgreSQL.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function updateTask(taskId, changes) {
    setLoading(true)
    setError('')
    try {
      await api.patch(`/api/v1/tasks/${taskId}`, changes, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice('Task update saved.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  function openTaskEditor(task) {
    setEditingTaskId(task.id)
    setTaskForm({
      title: task.title,
      description: task.description || '',
      project_id: task.project_id || '',
      parent_task_id: task.parent_task_id || '',
      assigned_to_id: task.assigned_to_id || '',
      due_date: task.due_date || '',
      priority: task.priority,
    })
    setShowTaskForm(true)
  }

  async function openTaskComments(task) {
    setCommentsTask(task)
    setTaskComments([])
    setTaskCommentBody('')
    setLoading(true)
    setError('')
    try {
      const response = await api.get(`/api/v1/tasks/${task.id}/comments`)
      setTaskComments(response.data)
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function createTaskComment(event) {
    event.preventDefault()
    if (!commentsTask || !taskCommentBody.trim()) return
    setLoading(true)
    setError('')
    try {
      await api.post(`/api/v1/tasks/${commentsTask.id}/comments`, { body: taskCommentBody.trim() }, { headers: await csrfHeaders() })
      const response = await api.get(`/api/v1/tasks/${commentsTask.id}/comments`)
      setTaskComments(response.data)
      setTaskCommentBody('')
      setNotice('Task comment added.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function openTaskHistory(task) {
    setHistoryTask(task)
    setTaskHistory([])
    setLoading(true)
    setError('')
    try {
      const response = await api.get(`/api/v1/tasks/${task.id}/history`)
      setTaskHistory(response.data)
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function submitTimeLog(event) {
    event.preventDefault()
    if (!timeLogTask) return
    setLoading(true)
    setError('')
    try {
      await api.post('/api/v1/time-logs', {
        task_id: timeLogTask.id,
        started_at: new Date(timeLogForm.started_at).toISOString(),
        ended_at: new Date(timeLogForm.ended_at).toISOString(),
        description: timeLogForm.description.trim() || null,
      }, { headers: await csrfHeaders() })
      setTimeLogTask(null)
      setTimeLogForm({ started_at: '', ended_at: '', description: '' })
      await loadWorkspace(user.role.key)
      setNotice('Work time logged.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function createIntern(event) {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      await api.post('/api/v1/interns', {
        ...internForm,
        team_id: internForm.team_id || null,
        mentor_id: internForm.mentor_id || null,
        end_date: internForm.end_date || null,
        stipend: internForm.stipend || null,
      }, { headers: await csrfHeaders() })
      setShowInternForm(false)
      await loadWorkspace(user.role.key)
      setNotice('Intern account and profile created.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function completeIntern(internId) {
    try {
      await api.patch(`/api/v1/interns/${internId}/status`, { status: 'completed' }, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice('Internship marked complete. Admin can issue the certificate after evaluation.')
    } catch (requestError) { setError(errorText(requestError)) }
  }

  async function createMeeting(event) {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      const payload = {
        ...meetingForm,
        starts_at: new Date(meetingForm.starts_at).toISOString(),
        ends_at: new Date(meetingForm.ends_at).toISOString(),
        team_id: meetingForm.team_id || null,
        participant_ids: user.role.key === 'employee' ? [] : meetingForm.participant_ids,
      }
      if (editingMeetingId) {
        await api.patch(`/api/v1/meetings/${editingMeetingId}`, payload, { headers: await csrfHeaders() })
        setNotice('Meeting updated.')
      } else {
        await api.post('/api/v1/meetings', payload, { headers: await csrfHeaders() })
        setNotice('Meeting scheduled and invitations sent.')
      }
      setShowMeetingForm(false)
      setEditingMeetingId(null)
      await loadWorkspace(user.role.key)
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  function openMeetingEditor(meeting) {
    setEditingMeetingId(meeting.id)
    setMeetingForm({
      title: meeting.title,
      agenda: meeting.agenda || '',
      starts_at: new Date(meeting.starts_at).toISOString().slice(0, 16),
      ends_at: new Date(meeting.ends_at).toISOString().slice(0, 16),
      visibility: meeting.visibility,
      team_id: meeting.team_id || '',
      location: meeting.location || '',
      join_url: meeting.join_url || '',
      participant_ids: meeting.participant_ids || [],
    })
    setShowMeetingForm(true)
  }

  async function cancelMeeting(meetingId) {
    if (!window.confirm('Cancel this meeting?')) return
    setLoading(true)
    try {
      await api.post(`/api/v1/meetings/${meetingId}/cancel`, {}, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice('Meeting cancelled.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function deleteMeeting(meetingId) {
    if (!window.confirm('Permanently delete this meeting?')) return
    setLoading(true)
    try {
      await api.delete(`/api/v1/meetings/${meetingId}`, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice('Meeting deleted.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function respondMeeting(meetingId, status) {
    try {
      await api.post(`/api/v1/meetings/${meetingId}/response`, { status }, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
    } catch (requestError) { setError(errorText(requestError)) }
  }

  async function openMeetingNotes(meeting) {
    setNotesMeeting(meeting)
    setMeetingNotes([])
    setMeetingNoteBody('')
    setPrivateMeetingNote(false)
    setLoading(true)
    setError('')
    try {
      const response = await api.get(`/api/v1/meetings/${meeting.id}/notes`)
      setMeetingNotes(response.data)
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function createMeetingNote(event) {
    event.preventDefault()
    if (!notesMeeting || !meetingNoteBody.trim()) return
    setLoading(true)
    setError('')
    try {
      await api.post(`/api/v1/meetings/${notesMeeting.id}/notes`, {
        body: meetingNoteBody.trim(),
        is_private: privateMeetingNote,
      }, { headers: await csrfHeaders() })
      const response = await api.get(`/api/v1/meetings/${notesMeeting.id}/notes`)
      setMeetingNotes(response.data)
      setMeetingNoteBody('')
      setNotice('Meeting note saved.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function createAnnouncement(event) {
    event.preventDefault()
    setLoading(true)
    setError('')
    try {
      const payload = {
        ...announcementForm,
        scope_id: announcementForm.scope_id || null,
        publish_at: announcementForm.publish_at ? new Date(announcementForm.publish_at).toISOString() : null,
        expires_at: announcementForm.expires_at ? new Date(announcementForm.expires_at).toISOString() : null,
      }
      if (editingAnnouncementId) {
        await api.patch(`/api/v1/announcements/${editingAnnouncementId}`, payload, { headers: await csrfHeaders() })
        setNotice('Announcement updated.')
      } else {
        await api.post('/api/v1/announcements', payload, { headers: await csrfHeaders() })
        setNotice('Announcement saved and published when scheduled.')
      }
      setShowAnnouncementForm(false)
      setEditingAnnouncementId(null)
      setAnnouncementForm({ title: '', body: '', scope_type: user.role.key === 'team_lead' ? 'team' : 'company', scope_id: '', publish_at: '', expires_at: '' })
      await loadWorkspace(user.role.key)
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  function openAnnouncementEditor(item) {
    setEditingAnnouncementId(item.id)
    setAnnouncementForm({
      title: item.title,
      body: item.body,
      scope_type: item.scope_type,
      scope_id: item.scope_id || '',
      publish_at: item.published_at ? new Date(item.published_at).toISOString().slice(0, 16) : '',
      expires_at: item.expires_at ? new Date(item.expires_at).toISOString().slice(0, 16) : '',
    })
    setShowAnnouncementForm(true)
  }

  async function publishAnnouncement(announcementId) {
    setLoading(true)
    try {
      await api.post(`/api/v1/announcements/${announcementId}/publish`, {}, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice('Announcement published.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function unpublishAnnouncement(announcementId) {
    if (!window.confirm('Unpublish this announcement?')) return
    setLoading(true)
    try {
      await api.post(`/api/v1/announcements/${announcementId}/unpublish`, {}, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice('Announcement unpublished.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function deleteAnnouncement(announcementId) {
    if (!window.confirm('Permanently delete this announcement?')) return
    setLoading(true)
    try {
      await api.delete(`/api/v1/announcements/${announcementId}`, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice('Announcement deleted.')
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function markAnnouncementRead(announcementId) {
    try {
      await api.post(`/api/v1/announcements/${announcementId}/read`, {}, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
    } catch (requestError) { setError(errorText(requestError)) }
  }

  async function markNotificationRead(notificationId) {
    try {
      await api.post(`/api/v1/notifications/${notificationId}/read`, {}, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
    } catch (requestError) { setError(errorText(requestError)) }
  }

  async function decideApproval(approvalId, decision) {
    try {
      await api.post(`/api/v1/approvals/${approvalId}/decision`, { decision, reason: decision === 'rejected' ? 'Rejected from approval workspace' : 'Approved' }, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice(`Approval ${decision}.`)
    } catch (requestError) { setError(errorText(requestError)) }
  }

  async function decideLeaveRequest(requestId, decision, reason) {
    try {
      await api.post(`/api/v1/leave/requests/${requestId}/decision`, { decision, reason: reason || null }, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice(`Leave request ${decision}.`)
      return true
    } catch (requestError) {
      setError(errorText(requestError))
      return false
    }
  }

  async function decideTimeLog(timeLogId, decision, reason) {
    try {
      await api.post(`/api/v1/time-logs/${timeLogId}/decision`, { decision, reason: reason || null }, { headers: await csrfHeaders() })
      await loadWorkspace(user.role.key)
      setNotice(`Time log ${decision}.`)
      return true
    } catch (requestError) {
      setError(errorText(requestError))
      return false
    }
  }

  async function filterReports(fromDate, toDate) {
    setLoading(true)
    setError('')
    try {
      const response = await api.get('/api/v1/reports/summary', { params: { from_date: fromDate, to_date: toDate } })
      setReportData(response.data)
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  async function exportAttendanceReport(fromDate, toDate) {
    setLoading(true)
    setError('')
    try {
      const response = await api.get('/api/v1/reports/attendance.csv', {
        params: { from_date: fromDate, to_date: toDate },
        responseType: 'blob',
      })
      const objectUrl = URL.createObjectURL(response.data)
      const link = document.createElement('a')
      link.href = objectUrl
      link.download = 'attendance-report.csv'
      link.click()
      URL.revokeObjectURL(objectUrl)
    } catch (requestError) { setError(errorText(requestError)) }
    finally { setLoading(false) }
  }

  if (stage !== 'workspace') {
    return <main className="auth-shell"><header className="auth-topbar"><Brand /><div className="auth-top-actions"><span className="secure-label"><i className="status-dot" /> Secure workspace</span><button className="icon-button" onClick={() => updateTheme(theme === 'dark' ? 'light' : 'dark')} aria-label="Toggle theme">{theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}</button></div></header><section className="auth-main"><div className="auth-copy"><p className="eyebrow"><i /> PEOPLE · PROJECTS · PERFORMANCE</p><h1>Clarity for<br /><em>every team.</em></h1><p>Your company workspace, thoughtfully brought together.</p><div className="auth-meta">DEEPVISION <i /> PEOPLE OPERATIONS</div></div><section className="auth-panel">
      {stage === 'roles' && <><div className="panel-heading"><span className="panel-index">01 / ACCESS</span><h2>Choose your workspace</h2><p>Select the role assigned to your account.</p></div><div className="role-grid">{roles.map((item) => { const Icon = roleIcons[item.key] || Users; return <button className="role-option" key={item.key} onClick={() => { setRole(item); setStage('login'); setError('') }}><span className="role-icon"><Icon size={18} /></span><span className="role-text"><strong>{item.name}</strong><small>{roleCopy[item.key] || 'Your company workspace.'}</small></span><ArrowRight className="role-arrow" size={16} /></button> })}</div>{roles.length === 0 && <p className="empty-inline">No roles available. Check the API and database migrations.</p>}<div className="panel-footnote"><LockKeyhole size={14} /> Access is checked against your account permissions.</div></>}
      {stage === 'login' && role && <><button className="back-link" onClick={() => setStage('roles')}><ArrowLeft size={15} /> All roles</button><div className="panel-heading compact-heading"><span className="panel-index">02 / {role.name.toUpperCase()}</span><h2>Welcome back</h2><p>Sign in to your {role.name.toLowerCase()} workspace.</p></div><form className="auth-form" onSubmit={submitLogin}><label>Email address<input type="email" autoComplete="username" placeholder="name@company.com" value={login.email} onChange={(event) => setLogin({ ...login, email: event.target.value })} required /></label><label>Password<span className="password-wrap"><input type={showPassword ? 'text' : 'password'} autoComplete="current-password" placeholder="Enter your password" value={login.password} onChange={(event) => setLogin({ ...login, password: event.target.value })} required /><button type="button" className="password-toggle" onClick={() => setShowPassword(!showPassword)} aria-label={showPassword ? 'Hide password' : 'Show password'}>{showPassword ? <EyeOff size={16} /> : <Eye size={16} />}</button></span></label><button className="primary-button" disabled={loading}>{loading ? 'Verifying…' : 'Continue'} <ArrowRight size={16} /></button></form><div className="panel-footnote"><ShieldCheck size={14} /> Role selection never grants extra access.</div></>}
      {stage === 'mfa' && <><button className="back-link" onClick={() => { setStage('login'); setChallenge(null) }}><ArrowLeft size={15} /> Back to sign in</button><div className="panel-heading compact-heading"><span className="panel-index">03 / AUTHENTICATOR</span><h2>{challenge?.enrollment_required ? 'Secure your account' : 'Verify it’s you'}</h2><p>{challenge?.enrollment_required ? 'Scan once with an authenticator app, then enter its six-digit code.' : 'Enter the six-digit code from your authenticator app.'}</p></div>{challenge?.qr_code_data_url && <div className="qr-frame"><img src={challenge.qr_code_data_url} alt="Authenticator enrollment QR code" /></div>}<form className="auth-form" onSubmit={submitMfa}><label>Authenticator code<input className="otp-input" inputMode="numeric" autoComplete="one-time-code" maxLength={6} pattern="[0-9]{6}" placeholder="000000" value={login.code} onChange={(event) => setLogin({ ...login, code: event.target.value.replace(/\D/g, '').slice(0, 6) })} required /></label><button className="primary-button" disabled={loading || login.code.length !== 6}>{loading ? 'Verifying…' : 'Verify and sign in'} <ArrowRight size={16} /></button></form><p className="small-note"><Fingerprint size={14} /> Recovery codes can be used if your device is unavailable.</p></>}
      {error && <div className="auth-error" role="alert"><X size={15} />{String(error)}</div>}</section></section><footer className="auth-footer"><span>DEEPVISION</span><span>Private company workspace</span><span>SESSION PROTECTED</span></footer></main>
  }

  const today = new Date().toISOString().slice(0, 10)
  const todayAttendance = attendance.find((item) => item.work_date === today)
  const title = page === 'people' ? 'People' : page[0].toUpperCase() + page.slice(1)
  const canManagePeople = user.role.key === 'admin'
  const canCreateDelivery = user.role.key === 'admin' || user.role.key === 'team_lead' || user.role.key === 'ceo'
  const canManageInterns = user.role.key === 'admin' || user.role.key === 'team_lead'
  const canPublishAnnouncements = user.role.key === 'admin' || user.role.key === 'team_lead' || user.role.key === 'ceo'
  const canCreateMeetings = user.role.key === 'admin' || user.role.key === 'team_lead' || user.role.key === 'ceo'
  const canReviewApprovals = ['admin', 'team_lead', 'ceo'].includes(user.role.key)
  return (
    <div className="app-shell">
      {mobileNav && <button className="mobile-scrim" onClick={() => setMobileNav(false)} aria-label="Close navigation" />}
      <aside className={`sidebar ${mobileNav ? 'sidebar-open' : ''}`}>
        <div className="sidebar-brand"><Brand /><button className="icon-button close-nav" onClick={() => setMobileNav(false)} aria-label="Close navigation"><X size={18} /></button></div>
        <div className="workspace-switcher"><span className="workspace-avatar">D</span><span><strong>DeepVision</strong><small>{user.role.name} workspace</small></span><ChevronDown size={15} /></div>
        <div className="nav-caption">WORKSPACE</div>
        <nav className="main-nav" aria-label="Main navigation">
          {navigation.filter((item) => (item.id !== 'approvals' || canReviewApprovals) && (item.id !== 'settings' || canManagePeople) && (!['attendance', 'leave'].includes(item.id) || ['employee', 'team_lead'].includes(user.role.key))).map(({ id, label, icon: Icon }) => <button key={id} className={`nav-item ${page === id ? 'nav-active' : ''}`} onClick={() => { setPage(id); setMobileNav(false) }}><Icon size={17} /><span>{label}</span>{page === id && <i className="nav-indicator" />}</button>)}
          {canManagePeople && <button className={`nav-item ${page === 'people' ? 'nav-active' : ''}`} onClick={() => { setPage('people'); setMobileNav(false) }}><Users size={17} /><span>People</span>{page === 'people' && <i className="nav-indicator" />}</button>}
        </nav>
        <div className="sidebar-bottom"><div className="sidebar-status"><i className="status-dot" /> API connected <span>LIVE</span></div><button className="profile-menu" onClick={() => setPage('profile')}><span className="user-avatar">{user.display_name.slice(0, 1).toUpperCase()}</span><span><strong>{user.display_name}</strong><small>{user.email}</small></span><ChevronDown size={15} /></button></div>
      </aside>
      <main className="main-area">
        <header className="topbar"><div className="topbar-left"><button className="icon-button mobile-menu" onClick={() => setMobileNav(true)} aria-label="Open navigation"><Menu size={19} /></button><div className="breadcrumb"><span>Workspace</span><i>/</i><strong>{title}</strong></div></div><div className="topbar-right"><span className="top-date">{new Intl.DateTimeFormat([], { month: 'short', day: 'numeric', year: 'numeric' }).format(new Date())}</span><button className="icon-button" onClick={() => updateTheme(theme === 'dark' ? 'light' : 'dark')} aria-label="Toggle theme" title="Toggle theme">{theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}</button><button className="icon-button" onClick={() => setPage('directory')} aria-label="Search directory" title="Search directory"><Search size={17} /></button><span className="topbar-divider" /><button className="icon-button" onClick={signOut} aria-label="Sign out" title="Sign out"><LogOut size={17} /></button></div></header>
        <div className="content-wrap">
          <div className="page-transition" key={page}>
          {(error || notice) && <div className={`notice-bar ${error ? 'notice-error' : ''}`} role={error ? 'alert' : 'status'}>{error || notice}<button className="icon-button" onClick={() => { setError(''); setNotice('') }} aria-label="Dismiss"><X size={15} /></button></div>}
          {page === 'overview' && <Overview user={user} summary={summary} attendance={attendance} balances={balances} requests={leaveRequests} directory={directory} projects={projects} tasks={tasks} current={todayAttendance} loading={loading} onMark={markAttendance} onNavigate={setPage} />}
          {page === 'projects' && <ProjectsPage projects={projects} canCreate={canCreateDelivery} canEdit={canManagePeople || user.role.key === 'ceo'} canManageMembers={canCreateDelivery} canArchive={canManagePeople || user.role.key === 'ceo'} canRequestClosure={user.role.key === 'team_lead'} isTeamLead={user.role.key === 'team_lead'} isCeo={user.role.key === 'ceo'} teams={teams} departments={departments} directory={directory} onCreate={() => { setEditingProjectId(null); setProjectForm({ name: '', description: '', start_date: '', deadline: '', priority: 'medium', status: 'planned', progress: 0, department_id: '', team_id: '', client_id: '', member_ids: [] }); setShowProjectForm(true) }} onEdit={openProjectEditor} onManageMembers={openProjectMembers} onArchive={archiveProject} onRestore={restoreProject} onDelete={deleteProject} onRequestClosure={requestProjectClosure} onClose={() => { setShowProjectForm(false); setEditingProjectId(null) }} showForm={showProjectForm} editingProject={Boolean(editingProjectId)} form={projectForm} setForm={setProjectForm} onSubmit={saveProject} loading={loading} />}
          {page === 'tasks' && <TasksPage tasks={tasks} projects={projects} directory={directory} timeLogs={timeLogs} canViewTime={['employee', 'team_lead', 'admin', 'ceo'].includes(user.role.key)} canCreate={canCreateDelivery} canEdit={['admin', 'team_lead', 'ceo'].includes(user.role.key)} canUpdate={['admin', 'team_lead', 'ceo'].includes(user.role.key)} canLogTime={['employee', 'team_lead', 'admin'].includes(user.role.key)} userId={user.id} isTeamLead={user.role.key === 'team_lead'} onCreate={() => { setEditingTaskId(null); setTaskForm({ title: '', description: '', project_id: '', parent_task_id: '', assigned_to_id: '', due_date: '', priority: 'medium' }); setShowTaskForm(true) }} onEdit={openTaskEditor} onClose={() => { setShowTaskForm(false); setEditingTaskId(null) }} showForm={showTaskForm} editingTask={Boolean(editingTaskId)} form={taskForm} setForm={setTaskForm} onSubmit={saveTask} onUpdate={updateTask} onComments={openTaskComments} onHistory={openTaskHistory} onLogTime={(task) => setTimeLogTask(task)} loading={loading} />}
          {page === 'interns' && <InternsPage interns={interns} canManage={canManageInterns} isAdmin={canManagePeople} onComplete={completeIntern} showForm={showInternForm} onCreate={() => setShowInternForm(true)} onClose={() => setShowInternForm(false)} form={internForm} setForm={setInternForm} onSubmit={createIntern} teams={teams} directory={directory} loading={loading} />}
          {page === 'meetings' && <MeetingsPage meetings={meetings} canCreate={canCreateMeetings} roleKey={user.role.key} teams={teams} directory={directory} showForm={showMeetingForm} editing={Boolean(editingMeetingId)} onCreate={() => { setEditingMeetingId(null); setMeetingForm({ title: '', agenda: '', starts_at: '', ends_at: '', visibility: 'participants', team_id: '', location: '', join_url: '', participant_ids: [] }); setShowMeetingForm(true) }} onClose={() => { setShowMeetingForm(false); setEditingMeetingId(null) }} form={meetingForm} setForm={setMeetingForm} onSubmit={createMeeting} onEdit={openMeetingEditor} onCancel={cancelMeeting} onDelete={deleteMeeting} onRespond={respondMeeting} onNotes={openMeetingNotes} loading={loading} />}
          {page === 'announcements' && <AnnouncementsPage announcements={announcements} notifications={notifications} canPublish={canPublishAnnouncements} isTeamLead={user.role.key === 'team_lead'} teams={teams} showForm={showAnnouncementForm} editing={Boolean(editingAnnouncementId)} onCreate={() => { setEditingAnnouncementId(null); setAnnouncementForm({ title: '', body: '', scope_type: user.role.key === 'team_lead' ? 'team' : 'company', scope_id: '', publish_at: '', expires_at: '' }); setShowAnnouncementForm(true) }} onClose={() => { setShowAnnouncementForm(false); setEditingAnnouncementId(null) }} form={announcementForm} setForm={setAnnouncementForm} onSubmit={createAnnouncement} onEdit={openAnnouncementEditor} onPublish={publishAnnouncement} onUnpublish={unpublishAnnouncement} onDelete={deleteAnnouncement} onRead={markAnnouncementRead} onNotificationRead={markNotificationRead} loading={loading} />}
          {page === 'approvals' && canReviewApprovals && <ApprovalsPage approvals={approvals} pendingLeaveRequests={pendingLeaveRequests} pendingTimeLogs={pendingTimeLogs} directory={directory} roleKey={user.role.key} onDecision={decideApproval} onLeaveDecision={decideLeaveRequest} onTimeLogDecision={decideTimeLog} loading={loading} />}
          {page === 'reports' && <ReportsPage data={reportData} loading={loading} canExport={user.role.key === 'admin' || user.role.key === 'team_lead' || user.role.key === 'ceo'} onFilter={filterReports} onExport={exportAttendanceReport} />}
          {page === 'attendance' && <AttendancePage records={attendance} current={todayAttendance} loading={loading} onMark={markAttendance} />}
          {page === 'leave' && <LeavePage balances={balances} requests={leaveRequests} types={leaveTypes} form={leaveForm} setForm={setLeaveForm} loading={loading} onSubmit={submitLeave} />}
          {page === 'directory' && <DirectoryPage entries={directory} />}
          {page === 'people' && <PeoplePage entries={directory} onCreate={() => setShowEmployeeForm(true)} />}
          {page === 'settings' && canManagePeople && <SettingsPage shifts={shifts} holidays={holidays} loading={loading} onSave={saveShift} onToggle={toggleShift} onSaveHoliday={saveHoliday} onToggleHoliday={toggleHoliday} />}
          {page === 'profile' && <ProfilePage user={user} theme={theme} onTheme={updateTheme} onSignOut={signOut} />}
          </div>
        </div>
        <footer className="main-footer"><span>DEEPVISION <i>/</i> {user.role.name.toUpperCase()}</span><span>Private data · Server-verified access</span></footer>
      </main>
    {commentsTask && <TaskCommentsDialog task={commentsTask} comments={taskComments} body={taskCommentBody} setBody={setTaskCommentBody} loading={loading} onClose={() => setCommentsTask(null)} onSubmit={createTaskComment} />}
    {historyTask && <TaskHistoryDialog task={historyTask} history={taskHistory} loading={loading} onClose={() => setHistoryTask(null)} />}
    {timeLogTask && <TimeLogDialog task={timeLogTask} form={timeLogForm} setForm={setTimeLogForm} loading={loading} onClose={() => setTimeLogTask(null)} onSubmit={submitTimeLog} />}
    {memberProject && <ProjectMembersDialog project={memberProject} members={projectMembers} directory={directory} form={projectMemberForm} setForm={setProjectMemberForm} loading={loading} onClose={() => setMemberProject(null)} onSubmit={addProjectMember} onRemove={removeProjectMember} />}
    {notesMeeting && <MeetingNotesDialog meeting={notesMeeting} notes={meetingNotes} body={meetingNoteBody} setBody={setMeetingNoteBody} isPrivate={privateMeetingNote} setIsPrivate={setPrivateMeetingNote} canWritePrivate={user.role.key === 'admin' || user.role.key === 'team_lead'} user={user} directory={directory} loading={loading} onClose={() => setNotesMeeting(null)} onSubmit={createMeetingNote} />}
    {showEmployeeForm && <Modal title="Create employee account" onClose={() => setShowEmployeeForm(false)}><form className="workspace-form" onSubmit={createEmployee}><label>Full name<input value={employeeForm.display_name} onChange={(event) => setEmployeeForm({ ...employeeForm, display_name: event.target.value })} required /></label><label>Work email<input type="email" value={employeeForm.email} onChange={(event) => setEmployeeForm({ ...employeeForm, email: event.target.value })} required /></label><div className="form-two"><label>Employee code<input value={employeeForm.employee_code} onChange={(event) => setEmployeeForm({ ...employeeForm, employee_code: event.target.value })} required /></label><label>Role<select value={employeeForm.role_key} onChange={(event) => setEmployeeForm({ ...employeeForm, role_key: event.target.value })}><option value="employee">Employee</option><option value="team_lead">Team Lead</option><option value="admin">Admin</option><option value="ceo">CEO</option></select></label></div><label>Temporary password<input type="password" minLength={12} value={employeeForm.password} onChange={(event) => setEmployeeForm({ ...employeeForm, password: event.target.value })} required /><small>12+ characters, including upper/lowercase, a number and a symbol.</small></label><div className="modal-actions"><button type="button" className="secondary-button" onClick={() => setShowEmployeeForm(false)}>Cancel</button><button className="primary-button" disabled={loading}>{loading ? 'Creating…' : 'Create account'} <ArrowRight size={15} /></button></div></form></Modal>}
    {recoveryCodes.length > 0 && <Modal title="Save your recovery codes" onClose={() => setRecoveryCodes([])}><p className="modal-copy">These are shown once. Store them somewhere private; each can only be used one time.</p><div className="recovery-grid">{recoveryCodes.map((code) => <code key={code}>{code}</code>)}</div><div className="modal-actions"><button className="primary-button" onClick={() => setRecoveryCodes([])}>I’ve saved them <Check size={15} /></button></div></Modal>}</div>
  )
}

function Brand() { return <a className="brand-lockup" href="#home" onClick={(event) => event.preventDefault()}><span className="brand-mark"><Command size={17} /></span><span>DeepVision</span></a> }
function Metric({ label, value, detail, icon: Icon, tone }) { return <article className="metric-card"><div className="metric-top"><span>{label}</span><span className={`metric-icon metric-${tone}`}><Icon size={17} /></span></div><strong className="metric-value">{value}</strong><span className="metric-detail">{detail}</span></article> }
function EmptyLine({ children }) { return <div className="empty-line"><i />{children}</div> }
function EmptyState({ icon: Icon, title, text }) { return <div className="table-empty"><Icon size={23} /><strong>{title}</strong><span>{text}</span></div> }

function ProjectsPage({ projects, canCreate, canEdit, canManageMembers, canArchive, canRequestClosure, isTeamLead, isCeo, teams, departments, directory, onCreate, onEdit, onManageMembers, onArchive, onRestore, onDelete, onRequestClosure, onClose, showForm, editingProject, form, setForm, onSubmit, loading }) {
  const [archiveTarget, setArchiveTarget] = useState(null)
  const [closureTarget, setClosureTarget] = useState(null)
  const [closureReason, setClosureReason] = useState('')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  async function confirmArchive() {
    if (await onArchive(archiveTarget)) setArchiveTarget(null)
  }
  async function submitClosureRequest(event) {
    event.preventDefault()
    if (await onRequestClosure(closureTarget, closureReason.trim())) {
      setClosureTarget(null)
      setClosureReason('')
    }
  }
  return (
    <section className="module-page">
      <div className="page-intro">
        <div><p className="eyebrow"><i /> DELIVERY</p><h1>{isCeo ? 'Projects Overview' : 'Projects'}</h1><p className="page-subtitle">{isCeo ? 'Monitor and manage all company projects.' : 'Projects visible to your account and assigned scope.'}</p></div>
        {canCreate && <button className="primary-button" onClick={onCreate}><Plus size={16} /> New project</button>}
      </div>
      {isCeo && <div className="metric-grid report-metrics">
        <Metric label="Total projects" value={projects.length} detail="All visible records" icon={BriefcaseBusiness} tone="violet" />
        <Metric label="Active" value={projects.filter((project) => project.status === 'active').length} detail="Currently in delivery" icon={Activity} tone="green" />
        <Metric label="Pending" value={projects.filter((project) => project.status === 'planned').length} detail="Awaiting start" icon={Clock3} tone="amber" />
        <Metric label="Completed" value={projects.filter((project) => project.status === 'completed').length} detail="Successfully delivered" icon={Check} tone="green" />
        <Metric label="On hold" value={projects.filter((project) => project.status === 'on_hold').length} detail="Temporarily paused" icon={Archive} tone="amber" />
        <Metric label="Overdue" value={projects.filter((project) => project.deadline && project.deadline < new Date().toISOString().slice(0, 10) && !['completed', 'archived', 'cancelled'].includes(project.status)).length} detail="Past deadline" icon={CalendarDays} tone="red" />
        <Metric label="Cancelled" value={projects.filter((project) => project.status === 'cancelled').length} detail="Cancelled projects" icon={X} tone="violet" />
      </div>}
      <section className="panel table-panel">
        <div className="section-heading"><div><span className="panel-index">PROJECT PORTFOLIO</span><h2>Visible projects</h2></div><span className="table-count">{projects.length} projects</span></div>
        <div className="directory-tools">
          <label className="search-field"><Search size={15} /><input placeholder="Search project name" value={search} onChange={(event) => setSearch(event.target.value)} /></label>
          <label>Status<select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="all">All statuses</option><option value="planned">Pending</option><option value="active">Active</option><option value="on_hold">On hold</option><option value="delayed">Delayed</option><option value="completed">Completed</option><option value="cancelled">Cancelled</option><option value="archived">Archived</option></select></label>
        </div>
        <div className="data-table">
          <div className="data-table-head"><span>PROJECT</span><span>STATUS</span><span>PRIORITY</span><span>PROGRESS</span><span>DEADLINE</span></div>
          {projects.filter((project) => `${project.name} ${project.id}`.toLowerCase().includes(search.toLowerCase()) && (statusFilter === 'all' || project.status === statusFilter)).map((project) => <div className="data-table-row" key={project.id}><strong>{project.name}</strong><span className={`pill pill-${project.status}`}>{project.status.replaceAll('_', ' ')}</span><span>{project.priority}</span><span>{Number(project.progress)}%</span><span>{project.deadline || 'No deadline'}</span>{canManageMembers && <button className="icon-button" title="Manage project members" aria-label={`Manage members for ${project.name}`} onClick={() => onManageMembers(project)}><Users size={15} /></button>}{canEdit && <button className="icon-button" title="Edit project" aria-label={`Edit ${project.name}`} onClick={() => onEdit(project)}><Pencil size={15} /></button>}{canRequestClosure && <button className="icon-button" title={`Request closure for ${project.name}`} aria-label={`Request closure for ${project.name}`} disabled={loading} onClick={() => { setClosureTarget(project); setClosureReason('') }}><ClipboardCheck size={15} /></button>}{project.archived_at ? canArchive && <button className="icon-button" title={`Restore ${project.name}`} aria-label={`Restore ${project.name}`} disabled={loading} onClick={() => onRestore(project)}><Archive size={15} /></button> : canArchive && <button className="icon-button" title={`Archive ${project.name}`} aria-label={`Archive ${project.name}`} disabled={loading} onClick={() => setArchiveTarget(project)}><Archive size={15} /></button>}{canArchive && isCeo && <button className="icon-button" title={`Delete ${project.name}`} aria-label={`Delete ${project.name}`} disabled={loading} onClick={() => onDelete(project)}><Trash2 size={15} /></button>}</div>)}
          {projects.filter((project) => `${project.name} ${project.id}`.toLowerCase().includes(search.toLowerCase()) && (statusFilter === 'all' || project.status === statusFilter)).length === 0 && <EmptyState icon={BriefcaseBusiness} title="No matching projects" text="Try another name or status filter." />}
        </div>
      </section>
      {showForm && <Modal title={editingProject ? 'Edit project' : 'Create project'} onClose={onClose}>
        <form className="workspace-form" onSubmit={onSubmit}>
          <label>Project name<input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} required /></label>
          <label>Description<textarea rows={3} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></label>
          {!editingProject && isTeamLead && <label>Owning team<select value={form.team_id} onChange={(event) => setForm({ ...form, team_id: event.target.value })} required disabled={teams.length === 0}>
            <option value="">{teams.length ? 'Choose a team' : 'No teams assigned'}</option>
            {teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}
          </select><small>The project will be visible within this team’s scope.</small></label>}
          {isCeo && <>
            <div className="form-two">
              <label>Department<select value={form.department_id} onChange={(event) => setForm({ ...form, department_id: event.target.value })}><option value="">Unassigned</option>{departments.map((department) => <option key={department.id} value={department.id}>{department.name}</option>)}</select></label>
              <label>Team<select value={form.team_id} onChange={(event) => setForm({ ...form, team_id: event.target.value })}><option value="">Unassigned</option>{teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label>
            </div>
            <label>Team members<select multiple value={form.member_ids} onChange={(event) => setForm({ ...form, member_ids: Array.from(event.target.selectedOptions, (option) => option.value) })}>{directory.map((person) => <option key={person.id} value={person.id}>{person.display_name}</option>)}</select></label>
          </>}
          <div className="form-two">
            <label>Start date<input type="date" value={form.start_date} onChange={(event) => setForm({ ...form, start_date: event.target.value })} /></label>
            <label>Deadline<input type="date" min={form.start_date} value={form.deadline} onChange={(event) => setForm({ ...form, deadline: event.target.value })} /></label>
          </div>
          <label>Priority<select value={form.priority} onChange={(event) => setForm({ ...form, priority: event.target.value })}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option><option value="urgent">Urgent</option></select></label>
          {(editingProject || isCeo) && <div className="form-two"><label>Status<select value={form.status} onChange={(event) => setForm({ ...form, status: event.target.value })}><option value="planned">Pending</option><option value="active">Active</option><option value="on_hold">On hold</option><option value="delayed">Delayed</option><option value="completed">Completed</option><option value="cancelled">Cancelled</option></select></label><label>Progress<input type="number" min="0" max="100" step="1" value={form.progress} onChange={(event) => setForm({ ...form, progress: event.target.value })} /></label></div>}
          <div className="modal-actions"><button type="button" className="secondary-button" onClick={onClose}>Cancel</button><button className="primary-button" disabled={loading || (!editingProject && isTeamLead && teams.length === 0)}>{loading ? 'Saving…' : editingProject ? 'Save changes' : 'Create project'} <ArrowRight size={15} /></button></div>
        </form>
      </Modal>}
      {archiveTarget && <Modal title="Archive project" onClose={() => setArchiveTarget(null)}>
        <div className="workspace-form"><p className="modal-copy">Archive {archiveTarget.name}? It will leave active project lists, while its records remain stored.</p><div className="modal-actions"><button type="button" className="secondary-button" disabled={loading} onClick={() => setArchiveTarget(null)}>Cancel</button><button type="button" className="primary-button" disabled={loading} onClick={confirmArchive}>{loading ? 'Archiving…' : 'Archive project'} <Archive size={15} /></button></div></div>
      </Modal>}
      {closureTarget && <Modal title="Request project closure" onClose={() => setClosureTarget(null)}>
        <form className="workspace-form" onSubmit={submitClosureRequest}>
          <p className="modal-copy">Send {closureTarget.name} to an Admin for closure review.</p>
          <label>Reason<textarea rows={4} maxLength={1000} minLength={10} value={closureReason} onChange={(event) => setClosureReason(event.target.value)} required /></label>
          <div className="modal-actions"><button type="button" className="secondary-button" disabled={loading} onClick={() => setClosureTarget(null)}>Cancel</button><button className="primary-button" disabled={loading || closureReason.trim().length < 10}>{loading ? 'Sending…' : 'Send request'} <ArrowRight size={15} /></button></div>
        </form>
      </Modal>}
    </section>
  )
}

function ProjectMembersDialog({ project, members, directory, form, setForm, loading, onClose, onSubmit, onRemove }) {
  const [removeTarget, setRemoveTarget] = useState(null)
  const availableMembers = directory.filter((person) => !members.some((member) => member.user_id === person.id))
  async function confirmRemoval() {
    if (await onRemove(removeTarget.user_id)) setRemoveTarget(null)
  }
  return (
    <Modal title={removeTarget ? 'Remove project member' : `Project members · ${project.name}`} onClose={onClose}>
      {removeTarget ? <div className="workspace-form">
        <p className="modal-copy">Remove {removeTarget.display_name} from {project.name}? Reassign their active tasks first.</p>
        <div className="modal-actions"><button type="button" className="secondary-button" disabled={loading} onClick={() => setRemoveTarget(null)}>Cancel</button><button type="button" className="primary-button" disabled={loading} onClick={confirmRemoval}>{loading ? 'Removing…' : 'Remove member'} <Trash2 size={15} /></button></div>
      </div> : <>
        <div className="meeting-notes-list">
          {members.map((member) => <article className="announcement-item" key={member.user_id}>
            <div className="announcement-heading"><strong>{member.display_name}</strong><span className="pill pill-neutral">{member.membership_role}</span></div>
            <div className="announcement-footer"><small>Added {new Date(member.created_at).toLocaleDateString()}</small><button type="button" className="icon-button" title={`Remove ${member.display_name}`} aria-label={`Remove ${member.display_name}`} disabled={loading} onClick={() => setRemoveTarget(member)}><Trash2 size={15} /></button></div>
          </article>)}
          {members.length === 0 && <EmptyState icon={Users} title="No members listed" text="Project members will appear here." />}
        </div>
        <form className="workspace-form" onSubmit={onSubmit}>
          <label>Account<select value={form.user_id} onChange={(event) => setForm({ ...form, user_id: event.target.value })} required disabled={availableMembers.length === 0}>
            <option value="">{availableMembers.length ? 'Choose an account' : 'No eligible accounts'}</option>
            {availableMembers.map((person) => <option key={person.id} value={person.id}>{person.display_name}</option>)}
          </select></label>
          <label>Project role<select value={form.membership_role} onChange={(event) => setForm({ ...form, membership_role: event.target.value })}><option value="member">Member</option><option value="lead">Lead</option></select></label>
          <div className="modal-actions"><button type="button" className="secondary-button" onClick={onClose}>Close</button><button className="primary-button" disabled={loading || availableMembers.length === 0}>{loading ? 'Adding…' : 'Add member'} <Plus size={15} /></button></div>
        </form>
      </>}
    </Modal>
  )
}

function TasksPage({ tasks, projects, directory, timeLogs, canViewTime, canCreate, canEdit, canUpdate, canLogTime, userId, isTeamLead, onCreate, onEdit, onClose, showForm, editingTask, form, setForm, onSubmit, onUpdate, onComments, onHistory, onLogTime, loading }) {
  const today = new Date().toISOString().slice(0, 10)
  const workloadByAssignee = new Map()
  for (const task of tasks) {
    if (['completed', 'cancelled'].includes(task.status)) continue
    const assigneeId = task.assigned_to_id || 'unassigned'
    const workload = workloadByAssignee.get(assigneeId) || {
      assigneeId,
      name: directory.find((person) => person.id === assigneeId)?.display_name || 'Unassigned',
      open: 0,
      overdue: 0,
      blocked: 0,
    }
    workload.open += 1
    if (task.due_date && task.due_date < today) workload.overdue += 1
    if (task.status === 'blocked') workload.blocked += 1
    workloadByAssignee.set(assigneeId, workload)
  }
  const workloadRows = [...workloadByAssignee.values()].sort((first, second) => second.open - first.open || first.name.localeCompare(second.name))
  return (
    <section className="module-page">
      <div className="page-intro"><div><p className="eyebrow"><i /> DELIVERY</p><h1>Tasks</h1><p className="page-subtitle">Assigned work, deadlines and progress.</p></div>{canCreate && <button className="primary-button" onClick={onCreate}><Plus size={16} /> New task</button>}</div>
      <section className="panel table-panel">
        <div className="section-heading"><div><span className="panel-index">TASK BOARD</span><h2>Visible tasks</h2></div><span className="table-count">{tasks.length} tasks</span></div>
        <div className="data-table">
          <div className="data-table-head"><span>TASK</span><span>STATUS</span><span>PRIORITY</span><span>DUE</span></div>
          {tasks.map((task) => {
            const parentTask = tasks.find((item) => item.id === task.parent_task_id)
            return <div className="data-table-row" key={task.id}>
            <strong>{task.title}{task.parent_task_id && <small className="row-subtext">Subtask of {parentTask?.title || 'parent task'}</small>}</strong><span className={`pill pill-${task.status}`}>{task.status.replaceAll('_', ' ')}</span><span>{task.priority}</span><span>{task.due_date || 'No due date'}</span>
            <button className="icon-button" title="Open task discussion" aria-label={`Open discussion for ${task.title}`} onClick={() => onComments(task)}><MessageSquare size={15} /></button>
            <button className="icon-button" title="View task history" aria-label={`View history for ${task.title}`} onClick={() => onHistory(task)}><History size={15} /></button>
            {canLogTime && task.assigned_to_id === userId && <button className="icon-button" title="Log time on task" aria-label={`Log time on ${task.title}`} onClick={() => onLogTime(task)}><Clock3 size={15} /></button>}
            {canUpdate && task.status !== 'completed' && task.status !== 'cancelled' && <button className="secondary-button compact-button" disabled={loading} onClick={() => onUpdate(task.id, { status: task.status === 'to_do' ? 'in_progress' : 'completed', progress: task.status === 'to_do' ? 10 : 100 })}>{task.status === 'to_do' ? 'Start' : 'Complete'}</button>}
            {canEdit && <button className="icon-button" title="Edit task" aria-label={`Edit ${task.title}`} onClick={() => onEdit(task)}><Pencil size={15} /></button>}
          </div>})}
          {tasks.length === 0 && <EmptyState icon={Check} title="No tasks in your scope" text="Assigned tasks appear here when they are created." />}
        </div>
      </section>
      {canEdit && <section className="panel table-panel">
        <div className="section-heading"><div><span className="panel-index">CAPACITY</span><h2>Workload by assignee</h2></div><span className="table-count">{workloadRows.length} people</span></div>
        <div className="data-table">
          <div className="data-table-head"><span>ASSIGNEE</span><span>OPEN</span><span>OVERDUE</span><span>BLOCKED</span></div>
          {workloadRows.map((workload) => <div className="data-table-row" key={workload.assigneeId}><strong>{workload.name}</strong><span>{workload.open}</span><span>{workload.overdue}</span><span>{workload.blocked}</span></div>)}
          {workloadRows.length === 0 && <EmptyLine>No open tasks to summarize.</EmptyLine>}
        </div>
      </section>}
      {canViewTime && <section className="panel table-panel">
        <div className="section-heading"><div><span className="panel-index">TIME TRACKING</span><h2>My recent time</h2></div><span className="table-count">{timeLogs.length} entries</span></div>
        <div className="data-table">
          <div className="data-table-head"><span>TASK</span><span>STARTED</span><span>DURATION</span><span>APPROVAL</span></div>
          {timeLogs.slice(0, 8).map((entry) => {
            const task = tasks.find((item) => item.id === entry.task_id)
            return <div className="data-table-row" key={entry.id}>
              <strong>{task?.title || 'General work'}</strong>
              <span>{new Date(entry.started_at).toLocaleString()}</span>
              <span>{entry.ended_at ? elapsedText(entry.started_at, entry.ended_at) : 'In progress'}</span>
              <span className={`pill pill-${entry.approval_status}`}>{entry.approval_status.replaceAll('_', ' ')}</span>
            </div>
          })}
          {timeLogs.length === 0 && <EmptyLine>No time logs recorded yet.</EmptyLine>}
        </div>
      </section>}
      {showForm && <Modal title={editingTask ? 'Edit task' : 'Create task'} onClose={onClose}>
        <form className="workspace-form" onSubmit={onSubmit}>
          <label>Task title<input value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} required /></label>
          <label>Description<textarea rows={3} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></label>
          {editingTask
            ? <label>Project<input value={projects.find((project) => project.id === form.project_id)?.name || 'Personal task'} disabled /></label>
            : <>
              <label>Project<select value={form.project_id} onChange={(event) => setForm({ ...form, project_id: event.target.value, parent_task_id: '' })} required={isTeamLead}><option value="">{isTeamLead ? 'Select your team project' : 'Personal task'}</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label>
              <label>Parent task (optional)<select value={form.parent_task_id} onChange={(event) => setForm({ ...form, parent_task_id: event.target.value })}><option value="">Top-level task</option>{tasks.filter((task) => task.project_id === (form.project_id || null)).map((task) => <option key={task.id} value={task.id}>{task.title}</option>)}</select></label>
            </>}
          <label>Assignee<select value={form.assigned_to_id} onChange={(event) => setForm({ ...form, assigned_to_id: event.target.value })}><option value="">Unassigned</option>{directory.map((person) => <option key={person.id} value={person.id}>{person.display_name}</option>)}</select></label>
          <div className="form-two"><label>Due date<input type="date" value={form.due_date} onChange={(event) => setForm({ ...form, due_date: event.target.value })} /></label><label>Priority<select value={form.priority} onChange={(event) => setForm({ ...form, priority: event.target.value })}><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option><option value="urgent">Urgent</option></select></label></div>
          <div className="modal-actions"><button type="button" className="secondary-button" onClick={onClose}>Cancel</button><button className="primary-button" disabled={loading}>{loading ? 'Saving…' : editingTask ? 'Save changes' : 'Create task'} <ArrowRight size={15} /></button></div>
        </form>
      </Modal>}
    </section>
  )
}

function TaskCommentsDialog({ task, comments, body, setBody, loading, onClose, onSubmit }) {
  return (
    <Modal title={`Task discussion · ${task.title}`} onClose={onClose}>
      <div className="meeting-notes-list">
        {loading && comments.length === 0 && <EmptyLine>Loading discussion…</EmptyLine>}
        {!loading && comments.length === 0 && <EmptyState icon={MessageSquare} title="No comments yet" text="Add the first comment to this task." />}
        {comments.map((comment) => <article className="announcement-item" key={comment.id}>
          <div className="announcement-heading"><strong>{comment.author_name}</strong></div>
          <p>{comment.body}</p>
          <small>{new Date(comment.created_at).toLocaleString()}</small>
        </article>)}
      </div>
      <form className="workspace-form" onSubmit={onSubmit}>
        <label>Add a comment<textarea rows={4} maxLength={5000} value={body} onChange={(event) => setBody(event.target.value)} required /></label>
        <div className="modal-actions"><button type="button" className="secondary-button" onClick={onClose}>Close</button><button className="primary-button" disabled={loading || !body.trim()}>{loading ? 'Saving…' : 'Add comment'} <MessageSquare size={15} /></button></div>
      </form>
    </Modal>
  )
}

function TaskHistoryDialog({ task, history, loading, onClose }) {
  return (
    <Modal title={`Task history · ${task.title}`} onClose={onClose}>
      <div className="meeting-notes-list">
        {loading && history.length === 0 && <EmptyLine>Loading history…</EmptyLine>}
        {!loading && history.length === 0 && <EmptyState icon={History} title="No history yet" text="Task changes will appear here." />}
        {history.map((entry) => <article className="announcement-item" key={entry.id}>
          <div className="announcement-heading"><strong>{entry.actor_name || 'System'}</strong><small>{new Date(entry.created_at).toLocaleString()}</small></div>
          <p>{entry.field_name.replaceAll('_', ' ')}: {entry.old_value ?? 'Created'} → {entry.new_value ?? 'Cleared'}</p>
        </article>)}
      </div>
      <div className="modal-actions"><button type="button" className="secondary-button" onClick={onClose}>Close</button></div>
    </Modal>
  )
}

function TimeLogDialog({ task, form, setForm, loading, onClose, onSubmit }) {
  return (
    <Modal title={`Log time · ${task.title}`} onClose={onClose}>
      <form className="workspace-form" onSubmit={onSubmit}>
        <div className="form-two">
          <label>Started<input type="datetime-local" value={form.started_at} max={form.ended_at || undefined} onChange={(event) => setForm({ ...form, started_at: event.target.value })} required /></label>
          <label>Ended<input type="datetime-local" value={form.ended_at} min={form.started_at || undefined} onChange={(event) => setForm({ ...form, ended_at: event.target.value })} required /></label>
        </div>
        <label>Description<textarea rows={3} maxLength={1000} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></label>
        <div className="modal-actions"><button type="button" className="secondary-button" onClick={onClose}>Cancel</button><button className="primary-button" disabled={loading}>{loading ? 'Saving…' : 'Save time log'} <Clock3 size={15} /></button></div>
      </form>
    </Modal>
  )
}

function InternsPage({ interns, canManage, isAdmin, onComplete, showForm, onCreate, onClose, form, setForm, onSubmit, teams, directory, loading }) {
  return <section className="module-page"><div className="page-intro"><div><p className="eyebrow"><i /> PEOPLE OPERATIONS</p><h1>Interns</h1><p className="page-subtitle">Mentorship, internship progress and completion records.</p></div>{canManage && <button className="primary-button" onClick={onCreate}><Plus size={16} /> Add intern</button>}</div><section className="panel table-panel"><div className="section-heading"><div><span className="panel-index">INTERNSHIP PROGRAM</span><h2>Visible interns</h2></div><span className="table-count">{interns.length} records</span></div><div className="data-table"><div className="data-table-head"><span>INTERN</span><span>STATUS</span><span>PERIOD</span><span>CERTIFICATE</span>{isAdmin && <span>STIPEND</span>}</div>{interns.map((intern) => <div className="data-table-row" key={intern.id}><strong>{intern.display_name}<small className="row-subtext">{intern.intern_code}</small></strong><span className={`pill pill-${intern.status}`}>{intern.status}</span><span>{intern.start_date} – {intern.end_date || 'Open'}</span><span>{intern.certificate_status.replaceAll('_', ' ')}</span>{isAdmin && <span>{intern.stipend == null ? '--' : intern.stipend}</span>}{canManage && intern.status === 'active' && <button className="secondary-button compact-button" disabled={loading} onClick={() => onComplete(intern.id)}>Complete</button>}</div>)}{interns.length === 0 && <EmptyState icon={Users} title="No interns in your scope" text="Assigned interns appear here when an authorized manager onboards them." />}</div></section>{showForm && <Modal title="Onboard intern" onClose={onClose}><form className="workspace-form" onSubmit={onSubmit}><label>Full name<input value={form.display_name} onChange={(event) => setForm({ ...form, display_name: event.target.value })} required /></label><label>Work email<input type="email" value={form.email} onChange={(event) => setForm({ ...form, email: event.target.value })} required /></label><div className="form-two"><label>Intern ID<input value={form.intern_code} onChange={(event) => setForm({ ...form, intern_code: event.target.value })} required /></label><label>Temporary password<input type="password" minLength={12} value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} required /></label></div><div className="form-two"><label>Start date<input type="date" value={form.start_date} onChange={(event) => setForm({ ...form, start_date: event.target.value })} required /></label><label>End date<input type="date" min={form.start_date} value={form.end_date} onChange={(event) => setForm({ ...form, end_date: event.target.value })} /></label></div><label>Team<select value={form.team_id} onChange={(event) => setForm({ ...form, team_id: event.target.value })}><option value="">No team</option>{teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label><label>Mentor<select value={form.mentor_id} onChange={(event) => setForm({ ...form, mentor_id: event.target.value })}><option value="">No mentor assigned</option>{directory.map((person) => <option key={person.id} value={person.id}>{person.display_name}</option>)}</select></label>{isAdmin && <label>Stipend<input type="number" min="0" step="0.01" value={form.stipend} onChange={(event) => setForm({ ...form, stipend: event.target.value })} /></label>}<div className="modal-actions"><button type="button" className="secondary-button" onClick={onClose}>Cancel</button><button className="primary-button" disabled={loading}>{loading ? 'Creating…' : 'Create intern account'} <ArrowRight size={15} /></button></div></form></Modal>}</section>
}

function MeetingsPage({ meetings, canCreate, roleKey, teams, directory, showForm, editing, onCreate, onClose, form, setForm, onSubmit, onEdit, onCancel, onDelete, onRespond, onNotes, loading }) {
  const isTeamLead = roleKey === 'team_lead'
  const isEmployee = roleKey === 'employee'
  return (
    <section className="module-page">
      <div className="page-intro">
        <div><p className="eyebrow"><i /> COLLABORATION</p><h1>Meetings</h1><p className="page-subtitle">Invitations, agendas and upcoming sessions.</p></div>
        {canCreate && <button className="primary-button" onClick={onCreate}><Plus size={16} /> Schedule meeting</button>}
      </div>
      <div className="meeting-list">
        {meetings.map((meeting) => <article className="panel meeting-item" key={meeting.id}>
          <div className="meeting-date"><strong>{new Date(meeting.starts_at).toLocaleDateString([], { day: '2-digit' })}</strong><span>{new Date(meeting.starts_at).toLocaleDateString([], { month: 'short' })}</span></div>
          <div className="meeting-main">
            <div className="meeting-heading"><h2>{meeting.title}</h2><span className={`pill pill-${meeting.status}`}>{meeting.status}</span></div>
            <p>{meeting.agenda || 'No agenda provided.'}</p>
            <div className="meeting-meta"><span>{new Date(meeting.starts_at).toLocaleString([], { weekday: 'short', hour: '2-digit', minute: '2-digit' })}</span><span>{meeting.participant_ids.length} participants</span>{meeting.location && <span>{meeting.location}</span>}</div>
          </div>
          <div className="meeting-actions">
            {meeting.join_url && <a className="text-action" href={meeting.join_url} target="_blank" rel="noreferrer">Join <ArrowRight size={14} /></a>}
            {['admin', 'ceo', 'team_lead'].includes(roleKey) && meeting.status === 'scheduled' && <button className="secondary-button compact-button" disabled={loading} onClick={() => onEdit(meeting)}>Edit</button>}
            {['admin', 'ceo', 'team_lead'].includes(roleKey) && meeting.status === 'scheduled' && <button className="secondary-button compact-button" disabled={loading} onClick={() => onCancel(meeting.id)}>Cancel</button>}
            {['admin', 'ceo'].includes(roleKey) && <button className="icon-button" title="Delete meeting" aria-label="Delete meeting" disabled={loading} onClick={() => onDelete(meeting.id)}><X size={15} /></button>}
            {meeting.status === 'scheduled' && <button className="icon-button" title="Open meeting notes" aria-label={`Open notes for ${meeting.title}`} onClick={() => onNotes(meeting)}><MessageSquare size={16} /></button>}
            {meeting.status === 'scheduled' && !['admin', 'ceo'].includes(roleKey) && <><button className="secondary-button compact-button" disabled={loading} onClick={() => onRespond(meeting.id, 'accepted')}>Accept</button><button className="icon-button" title="Decline invitation" aria-label="Decline invitation" onClick={() => onRespond(meeting.id, 'declined')}><X size={15} /></button></>}
          </div>
        </article>)}
        {meetings.length === 0 && <section className="panel"><EmptyState icon={CalendarDays} title="No meetings in your schedule" text="Invitations and scheduled meetings will appear here." /></section>}
      </div>
      {showForm && <Modal title={editing ? 'Edit meeting' : 'Schedule a meeting'} onClose={onClose}>
        <form className="workspace-form" onSubmit={onSubmit}>
          <label>Meeting title<input value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} required /></label>
          <label>Agenda<textarea rows={3} value={form.agenda} onChange={(event) => setForm({ ...form, agenda: event.target.value })} /></label>
          <div className="form-two"><label>Starts<input type="datetime-local" value={form.starts_at} onChange={(event) => setForm({ ...form, starts_at: event.target.value })} required /></label><label>Ends<input type="datetime-local" min={form.starts_at} value={form.ends_at} onChange={(event) => setForm({ ...form, ends_at: event.target.value })} required /></label></div>
          {isTeamLead && <label>Team<select value={form.team_id} onChange={(event) => setForm({ ...form, team_id: event.target.value, visibility: 'team' })} required><option value="">Choose your team</option>{teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label>}
          {!isEmployee && <label>Participants<select multiple value={form.participant_ids} onChange={(event) => setForm({ ...form, participant_ids: Array.from(event.target.selectedOptions, (option) => option.value) })}>{directory.map((person) => <option key={person.id} value={person.id}>{person.display_name}</option>)}</select></label>}
          <label>Location or link<input value={form.location} onChange={(event) => setForm({ ...form, location: event.target.value })} /></label>
          <div className="modal-actions"><button type="button" className="secondary-button" onClick={onClose}>Cancel</button><button className="primary-button" disabled={loading}>{loading ? 'Scheduling…' : 'Schedule meeting'} <ArrowRight size={15} /></button></div>
        </form>
      </Modal>}
    </section>
  )
}

function MeetingNotesDialog({ meeting, notes, body, setBody, isPrivate, setIsPrivate, canWritePrivate, user, directory, loading, onClose, onSubmit }) {
  return (
    <Modal title={`Meeting notes · ${meeting.title}`} onClose={onClose}>
      <div className="meeting-notes-list">
        {loading && notes.length === 0 && <EmptyLine>Loading notes…</EmptyLine>}
        {!loading && notes.length === 0 && <EmptyState icon={MessageSquare} title="No notes yet" text="Add the first shared note for this meeting." />}
        {notes.map((note) => {
          const author = directory.find((person) => person.id === note.author_id)
          const authorName = author?.display_name || (note.author_id === user.id ? user.display_name : 'Meeting participant')
          return <article className="announcement-item" key={note.id}>
            <div className="announcement-heading"><strong>{authorName}</strong>{note.is_private && <span className="pill pill-neutral">Private</span>}</div>
            <p>{note.body}</p>
            <small>{new Date(note.created_at).toLocaleString()}</small>
          </article>
        })}
      </div>
      <form className="workspace-form" onSubmit={onSubmit}>
        <label>Add a note<textarea rows={4} maxLength={12000} value={body} onChange={(event) => setBody(event.target.value)} required /></label>
        {canWritePrivate && <label>Visibility<select value={isPrivate ? 'private' : 'shared'} onChange={(event) => setIsPrivate(event.target.value === 'private')}><option value="shared">Shared with meeting audience</option><option value="private">Private note</option></select></label>}
        <div className="modal-actions"><button type="button" className="secondary-button" onClick={onClose}>Close</button><button className="primary-button" disabled={loading || !body.trim()}>{loading ? 'Saving…' : 'Save note'} <Check size={15} /></button></div>
      </form>
    </Modal>
  )
}

function AnnouncementsPage({ announcements, notifications, canPublish, isTeamLead, teams, showForm, editing, onCreate, onClose, form, setForm, onSubmit, onEdit, onPublish, onUnpublish, onDelete, onRead, onNotificationRead, loading }) {
  return (
    <section className="module-page">
      <div className="page-intro"><div><p className="eyebrow"><i /> COMPANY UPDATES</p><h1>Announcements</h1><p className="page-subtitle">Notices for authorized audiences and recent notifications.</p></div>{canPublish && <button className="primary-button" onClick={onCreate}><Plus size={16} /> New announcement</button>}</div>
      <div className="dashboard-grid">
        <section className="panel">
          <div className="section-heading"><div><span className="panel-index">UPDATES</span><h2>Announcements</h2></div><span className="table-count">{announcements.length}</span></div>
          {announcements.map((item) => (
            <article className="announcement-item" key={item.id}>
              <div className="announcement-heading"><h3>{item.title}</h3>{!item.is_read && <span className="pill pill-pending">Unread</span>}</div>
              <p>{item.body}</p>
              <div className="announcement-footer"><span>{item.scope_type} · {item.published_at ? new Date(item.published_at).toLocaleDateString() : 'Scheduled'}</span>{canPublish && <><button className="text-action" onClick={() => onEdit(item)}>Edit</button>{item.status === 'published' ? <button className="text-action" onClick={() => onUnpublish(item.id)}>Unpublish</button> : <button className="text-action" onClick={() => onPublish(item.id)}>Publish</button>}<button className="text-action" onClick={() => onDelete(item.id)}>Delete</button></>}{!item.is_read && <button className="text-action" onClick={() => onRead(item.id)}>Mark read <Check size={14} /></button>}</div>
            </article>
          ))}
          {announcements.length === 0 && <EmptyState icon={Megaphone} title="No announcements" text="Published updates for your audience will appear here." />}
        </section>
        <section className="panel">
          <div className="section-heading"><div><span className="panel-index">INBOX</span><h2>Notifications</h2></div><span className="table-count">{notifications.filter((item) => !item.read_at).length} unread</span></div>
          {notifications.slice(0, 12).map((item) => <div className="notification-row" key={item.id}><span className={`notification-mark ${item.read_at ? '' : 'notification-unread'}`} /><div><strong>{item.title}</strong><small>{item.body}</small><small>{new Date(item.created_at).toLocaleString()}</small></div>{!item.read_at && <button className="icon-button" title="Mark read" aria-label="Mark read" onClick={() => onNotificationRead(item.id)}><Check size={15} /></button>}</div>)}
          {notifications.length === 0 && <EmptyLine>No notifications.</EmptyLine>}
        </section>
      </div>
      {showForm && <Modal title={editing ? 'Edit announcement' : 'Publish announcement'} onClose={onClose}>
        <form className="workspace-form" onSubmit={onSubmit}>
          <label>Title<input value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} required /></label>
          <label>Message<textarea rows={5} value={form.body} onChange={(event) => setForm({ ...form, body: event.target.value })} required /></label>
          {isTeamLead ? <label>Team<select value={form.scope_id} onChange={(event) => setForm({ ...form, scope_id: event.target.value, scope_type: 'team' })} required><option value="">Choose your team</option>{teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}</select></label> : <label>Audience<select value={form.scope_type} onChange={(event) => setForm({ ...form, scope_type: event.target.value, scope_id: '' })}><option value="company">Entire company</option><option value="role">Specific role</option><option value="department">Department</option><option value="team">Team</option></select></label>}
          <div className="form-two"><label>Publish date/time<input type="datetime-local" value={form.publish_at} onChange={(event) => setForm({ ...form, publish_at: event.target.value })} /></label><label>Expiry date/time<input type="datetime-local" min={form.publish_at} value={form.expires_at} onChange={(event) => setForm({ ...form, expires_at: event.target.value })} /></label></div>
          <div className="modal-actions"><button type="button" className="secondary-button" onClick={onClose}>Cancel</button><button className="primary-button" disabled={loading}>{loading ? 'Saving…' : editing ? 'Save changes' : 'Publish'} <ArrowRight size={15} /></button></div>
        </form>
      </Modal>}
    </section>
  )
}

function ApprovalsPage({ approvals, pendingLeaveRequests, pendingTimeLogs, directory, roleKey, onDecision, onLeaveDecision, onTimeLogDecision, loading }) {
  const canDecide = roleKey === 'admin' || roleKey === 'team_lead' || roleKey === 'ceo'
  const [rejectionTarget, setRejectionTarget] = useState(null)
  const [rejectionReason, setRejectionReason] = useState('')
  const [timeLogRejectionTarget, setTimeLogRejectionTarget] = useState(null)
  const [timeLogRejectionReason, setTimeLogRejectionReason] = useState('')

  async function rejectLeave(event) {
    event.preventDefault()
    const saved = await onLeaveDecision(rejectionTarget.id, 'rejected', rejectionReason.trim())
    if (saved) {
      setRejectionTarget(null)
      setRejectionReason('')
    }
  }

  async function rejectTimeLog(event) {
    event.preventDefault()
    const saved = await onTimeLogDecision(timeLogRejectionTarget.id, 'rejected', timeLogRejectionReason.trim())
    if (saved) {
      setTimeLogRejectionTarget(null)
      setTimeLogRejectionReason('')
    }
  }

  return (
    <section className="module-page">
      <div className="page-intro"><div><p className="eyebrow"><i /> BUSINESS OPERATIONS</p><h1>Approvals</h1><p className="page-subtitle">Requests assigned to you and requests you submitted.</p></div></div>
      {['admin', 'team_lead'].includes(roleKey) && <section className="panel table-panel">
        <div className="section-heading"><div><span className="panel-index">PEOPLE OPERATIONS</span><h2>Pending leave requests</h2></div><span className="table-count">{pendingLeaveRequests.length} awaiting review</span></div>
        <div className="approval-list">
          {pendingLeaveRequests.map((request) => {
            const requester = directory.find((person) => person.id === request.user_id)
            return <article className="approval-item" key={request.id}>
              <div className="approval-heading"><div><span className="panel-index">{requester?.display_name || 'Team member'}</span><h3>{request.leave_type}</h3></div><span className="pill pill-pending">Pending</span></div>
              <p>{request.start_date} – {request.end_date} · {request.requested_days} days</p>
              <p>{request.reason}</p>
              <small>Submitted {new Date(request.created_at).toLocaleDateString()}</small>
              <div className="approval-actions"><button className="secondary-button" onClick={() => { setRejectionTarget(request); setRejectionReason('') }}>Reject</button><button className="primary-button" onClick={() => onLeaveDecision(request.id, 'approved')}>Approve <Check size={15} /></button></div>
            </article>
          })}
          {pendingLeaveRequests.length === 0 && <EmptyState icon={CalendarDays} title="No pending leave" text="Leave requests for your authorized scope will appear here." />}
        </div>
      </section>}
      {['admin', 'team_lead'].includes(roleKey) && <section className="panel table-panel">
        <div className="section-heading"><div><span className="panel-index">TIME TRACKING</span><h2>Pending time logs</h2></div><span className="table-count">{pendingTimeLogs.length} awaiting review</span></div>
        <div className="approval-list">
          {pendingTimeLogs.map((entry) => <article className="approval-item" key={entry.id}>
            <div className="approval-heading"><div><span className="panel-index">{entry.user_name}</span><h3>{entry.task_title || 'General work'}</h3></div><span className="pill pill-pending">Pending</span></div>
            <p>{new Date(entry.started_at).toLocaleString()} – {entry.ended_at ? new Date(entry.ended_at).toLocaleString() : 'In progress'}{entry.ended_at ? ` · ${elapsedText(entry.started_at, entry.ended_at)}` : ''}</p>
            {entry.description && <p>{entry.description}</p>}
            <div className="approval-actions"><button className="secondary-button" disabled={loading} onClick={() => { setTimeLogRejectionTarget(entry); setTimeLogRejectionReason('') }}>Reject</button><button className="primary-button" disabled={loading} onClick={() => onTimeLogDecision(entry.id, 'approved')}>Approve <Check size={15} /></button></div>
          </article>)}
          {pendingTimeLogs.length === 0 && <EmptyState icon={Clock3} title="No pending time logs" text="Employee time entries awaiting review will appear here." />}
        </div>
      </section>}
      <div className="approval-list">
        {approvals.map((approval) => <article className="panel approval-item" key={approval.id}>
          <div className="approval-heading"><div><span className="panel-index">{approval.scope_type.toUpperCase()} SCOPE</span><h2>{approval.request_type.replaceAll('_', ' ')}</h2></div><span className={`pill pill-${approval.status}`}>{approval.status}</span></div>
          <p>{approval.payload?.project_name || approval.resource_type}{!approval.payload?.project_name && approval.resource_id ? ` · ${approval.resource_id}` : ''}</p>
          {approval.payload?.reason && <p>{approval.payload.reason}</p>}
          <small>Requested {new Date(approval.created_at).toLocaleString()}</small>
          {canDecide && approval.status === 'pending' && approval.can_decide && <div className="approval-actions"><button className="secondary-button" onClick={() => onDecision(approval.id, 'rejected')}>Reject</button><button className="primary-button" onClick={() => onDecision(approval.id, 'approved')}>Approve <Check size={15} /></button></div>}
        </article>)}
        {approvals.length === 0 && <section className="panel"><EmptyState icon={ClipboardCheck} title="No other approvals" text="Approval requests assigned to you will appear here." /></section>}
      </div>
      {rejectionTarget && <Modal title="Reject leave request" onClose={() => setRejectionTarget(null)}>
        <form className="workspace-form" onSubmit={rejectLeave}>
          <p className="modal-copy">A reason is required before this request can be rejected.</p>
          <label>Reason<textarea rows={4} maxLength={500} value={rejectionReason} onChange={(event) => setRejectionReason(event.target.value)} required /></label>
          <div className="modal-actions"><button type="button" className="secondary-button" onClick={() => setRejectionTarget(null)}>Cancel</button><button className="primary-button" disabled={!rejectionReason.trim()}>Confirm rejection</button></div>
        </form>
      </Modal>}
      {timeLogRejectionTarget && <Modal title="Reject time log" onClose={() => setTimeLogRejectionTarget(null)}>
        <form className="workspace-form" onSubmit={rejectTimeLog}>
          <p className="modal-copy">A reason is required before this time log can be rejected.</p>
          <label>Reason<textarea rows={4} maxLength={500} value={timeLogRejectionReason} onChange={(event) => setTimeLogRejectionReason(event.target.value)} required /></label>
          <div className="modal-actions"><button type="button" className="secondary-button" onClick={() => setTimeLogRejectionTarget(null)}>Cancel</button><button className="primary-button" disabled={loading || !timeLogRejectionReason.trim()}>Confirm rejection</button></div>
        </form>
      </Modal>}
    </section>
  )
}

function ReportsPage({ data, loading, canExport, onFilter, onExport }) {
  const today = new Date().toISOString().slice(0, 10)
  const monthAgo = new Date(new Date().getTime() - 29 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10)
  const [fromDate, setFromDate] = useState(monthAgo)
  const [toDate, setToDate] = useState(today)
  function submitFilters(event) {
    event.preventDefault()
    onFilter(fromDate, toDate)
  }
  return (
    <section className="module-page">
      <div className="page-intro"><div><p className="eyebrow"><i /> BUSINESS INTELLIGENCE</p><h1>Reports</h1><p className="page-subtitle">Metrics are calculated from records visible to your role.</p></div></div>
      <section className="panel report-filters">
        <form onSubmit={submitFilters}>
          <label>From<input type="date" value={fromDate} max={toDate} onChange={(event) => setFromDate(event.target.value)} /></label>
          <label>To<input type="date" value={toDate} min={fromDate} onChange={(event) => setToDate(event.target.value)} /></label>
          <button className="secondary-button" disabled={loading}>Apply filters</button>
          {canExport && <button type="button" className="primary-button" disabled={loading} onClick={() => onExport(fromDate, toDate)}><FileText size={15} /> Export attendance CSV</button>}
        </form>
      </section>
      {!data ? <section className="panel"><EmptyState icon={FileText} title="No report data loaded" text="Choose a date range and apply filters." /></section> : <>
        <div className="metric-grid report-metrics">
          <Metric label="Employees" value={data.employee_count} detail="In your authorized scope" icon={Users} tone="violet" />
          <Metric label="Active projects" value={data.active_projects} detail={`${data.delayed_projects} delayed`} icon={BriefcaseBusiness} tone="green" />
          <Metric label="Tasks in progress" value={data.open_tasks} detail={`${data.completed_tasks} completed`} icon={Check} tone="amber" />
        </div>
        <div className="dashboard-grid report-grid">
          <section className="panel report-chart-panel">
            <div className="section-heading"><div><span className="panel-index">ATTENDANCE</span><h2>Daily trend</h2></div><span className="table-count">{data.attendance_days} days with records</span></div>
            {data.attendance_trend.length
              ? <div className="report-chart"><Suspense fallback={<div className="report-chart-loading" role="status">Loading attendance chart…</div>}><ReportChart data={data.attendance_trend} /></Suspense></div>
              : <EmptyState icon={CalendarDays} title="No attendance trend yet" text="Attendance records will appear after check-ins." />}
          </section>
          <section className="panel">
            <div className="section-heading"><div><span className="panel-index">PEOPLE</span><h2>Department distribution</h2></div></div>
            {data.department_distribution.map((item) => <div className="balance-row" key={item.department_id || 'unassigned'}><div className="balance-title"><strong>{item.department}</strong><span>{item.employee_count}</span></div><div className="balance-track"><span style={{ width: `${data.employee_count ? item.employee_count / data.employee_count * 100 : 0}%` }} /></div></div>)}
            {data.department_distribution.length === 0 && <EmptyLine>No department profiles in this scope.</EmptyLine>}
          </section>
        </div>
        <div className="dashboard-grid report-grid">
          <section className="panel">
            <div className="section-heading"><div><span className="panel-index">LEAVE</span><h2>Requests</h2></div></div>
            <div className="report-number-row"><span>Pending</span><strong>{data.leave_pending}</strong></div>
            <div className="report-number-row"><span>Approved</span><strong>{data.leave_approved}</strong></div>
            <div className="report-number-row"><span>Late arrivals</span><strong>{data.late_records}</strong></div>
            <div className="report-number-row"><span>Time logged</span><strong>{Math.floor(data.time_logged_minutes / 60)}h {data.time_logged_minutes % 60}m</strong></div>
          </section>
          <section className="panel">
            <div className="section-heading"><div><span className="panel-index">BUSINESS DATA</span><h2>Financial summary</h2></div></div>
            <div className="empty-panel"><LockKeyhole size={21} /><strong>Not configured</strong><span>No financial data source is connected. No revenue figures are shown.</span></div>
          </section>
        </div>
      </>}
    </section>
  )
}

function LegacyOverview({ user, summary, attendance, balances, requests, directory, current, loading, onMark, onNavigate }) {
  const employee = user.role.key === 'employee'
  const attendanceValue = employee ? current?.status || 'Not recorded' : summary?.attendance_rate == null ? '--' : `${summary.attendance_rate}%`
  return <section className="module-page"><div className="page-intro"><div><p className="eyebrow"><i /> {user.role.name.toUpperCase()} OVERVIEW</p><h1>Good {new Date().getHours() < 12 ? 'morning' : new Date().getHours() < 18 ? 'afternoon' : 'evening'}, {user.display_name.split(' ')[0]}.</h1><p className="page-subtitle">Here’s your workspace at a glance.</p></div><div className="intro-date"><CalendarDays size={16} />{new Intl.DateTimeFormat([], { month: 'short', day: 'numeric', year: 'numeric' }).format(new Date())}</div></div><div className="metric-grid"><Metric label={employee ? 'Today’s attendance' : 'Attendance rate'} value={attendanceValue} detail={employee ? current?.check_in_at ? `Checked in at ${timeText(current.check_in_at)}` : 'No check-in recorded' : `${summary?.present_employee_count ?? '--'} present today`} icon={Activity} tone="violet" /><Metric label={employee ? 'Leave available' : 'Pending leave'} value={employee ? `${summary?.leave_available_days ?? '0'} days` : summary?.pending_leave_requests ?? '--'} detail={employee ? 'Across configured leave types' : 'Awaiting your review'} icon={CalendarDays} tone="green" /><Metric label={employee ? 'Projects and tasks' : 'Active people'} value={employee ? 'Not configured' : summary?.employee_count ?? '--'} detail={employee ? 'No project or task records available' : user.role.key === 'team_lead' ? 'In assigned teams' : 'Active employee profiles'} icon={employee ? BriefcaseBusiness : Users} tone="amber" /></div><div className="dashboard-grid"><section className="panel"><div className="section-heading"><div><span className="panel-index">TODAY</span><h2>Attendance</h2></div><button className="text-action" onClick={() => onNavigate('attendance')}>History <ArrowRight size={15} /></button></div><div className="attendance-highlight"><span className={`attendance-mark ${current?.check_in_at ? 'attendance-on' : ''}`}><Clock3 size={20} /></span><div className="attendance-copy"><strong>{current?.check_out_at ? 'Day completed' : current?.check_in_at ? 'You’re checked in' : 'No check-in yet'}</strong><span>{current?.check_in_at ? `Started at ${timeText(current.check_in_at)}` : 'Check in when you begin work.'}</span></div>{!current?.check_in_at ? <button className="primary-button compact-button" disabled={loading} onClick={() => onMark('check-in')}><Plus size={15} /> Check in</button> : !current?.check_out_at ? <button className="secondary-button compact-button" disabled={loading} onClick={() => onMark('check-out')}>Check out <ArrowRight size={15} /></button> : <span className="complete-label"><Check size={14} /> Complete</span>}</div><div className="table-heading"><span>RECENT DAYS</span><span>IN</span><span>OUT</span><span>STATUS</span></div>{attendance.slice(0, 4).map((item) => <div className="attendance-row" key={item.id}><span>{new Date(`${item.work_date}T12:00:00`).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' })}</span><span>{timeText(item.check_in_at)}</span><span>{timeText(item.check_out_at)}</span><span className={`pill pill-${item.status}`}>{item.status}</span></div>)}{attendance.length === 0 && <EmptyLine>No attendance recorded yet.</EmptyLine>}</section><section className="panel"><div className="section-heading"><div><span className="panel-index">TIME AWAY</span><h2>Leave balance</h2></div><button className="text-action" onClick={() => onNavigate('leave')}>Requests <ArrowRight size={15} /></button></div>{balances.slice(0, 3).map((item) => <div className="balance-row" key={`${item.leave_type}-${item.year}`}><div className="balance-title"><strong>{item.leave_type}</strong><span>{item.available_days} days available</span></div><div className="balance-track"><span style={{ width: `${Math.min(100, Number(item.allocated_days) ? Number(item.available_days) / Number(item.allocated_days) * 100 : 0)}%` }} /></div><small>{item.used_days} used · {item.pending_days} pending</small></div>)}{balances.length === 0 && <EmptyState icon={CalendarDays} title="No leave types configured" text="Balances appear after policies are set up." />}<div className="leave-recent"><span className="panel-index">RECENT REQUESTS</span>{requests.slice(0, 2).map((item) => <div className="leave-row" key={item.id}><div><strong>{item.leave_type}</strong><small>{item.start_date} – {item.end_date}</small></div><span className={`pill pill-${item.status}`}>{item.status}</span></div>)}{requests.length === 0 && <EmptyLine>No leave requests yet.</EmptyLine>}</div></section></div><div className="lower-grid"><section className="panel"><div className="section-heading"><div><span className="panel-index">WORKSPACE</span><h2>Projects and tasks</h2></div></div><div className="module-empty"><span className="module-icon"><BriefcaseBusiness size={18} /></span><div><strong>No project data</strong><p>Project and task modules are not configured yet.</p></div><span className="config-state">NOT CONFIGURED</span></div></section><section className="panel"><div className="section-heading"><div><span className="panel-index">YOUR COMPANY</span><h2>People</h2></div><button className="text-action" onClick={() => onNavigate('directory')}>Directory <ArrowRight size={15} /></button></div>{directory.slice(0, 4).map((person) => <div className="person-row" key={person.id}><span className="person-avatar">{person.display_name.slice(0, 1).toUpperCase()}</span><div><strong>{person.display_name}</strong><small>{person.designation || person.department || 'Team member'}</small></div></div>)}{directory.length === 0 && <EmptyLine>No directory entries.</EmptyLine>}</section></div></section>
}

function Overview(props) {
  const { user, summary, attendance, balances, requests, directory, projects, tasks, current, loading, onMark, onNavigate } = props
  const roleKey = user.role.key
  const isEmployee = roleKey === 'employee'
  const canUseSelfService = isEmployee || roleKey === 'team_lead'

  if (!['employee', 'team_lead', 'admin', 'ceo'].includes(roleKey)) {
    return <LegacyOverview {...props} />
  }

  const attendanceValue = isEmployee
    ? current?.status || 'Not recorded'
    : summary?.attendance_rate == null ? '--' : `${summary.attendance_rate}%`
  const peopleCount = summary?.employee_count ?? directory.length
  const projectCount = summary?.active_project_count ?? projects.length
  const openTaskCount = summary?.open_task_count ?? tasks.filter((task) => !['completed', 'cancelled'].includes(task.status)).length

  return (
    <section className="module-page">
      <div className="page-intro">
        <div>
          <p className="eyebrow"><i /> {user.role.name.toUpperCase()} OVERVIEW</p>
          <h1>Good {new Date().getHours() < 12 ? 'morning' : new Date().getHours() < 18 ? 'afternoon' : 'evening'}, {user.display_name.split(' ')[0]}.</h1>
          <p className="page-subtitle">Your team’s work, people and priorities at a glance.</p>
        </div>
        <div className="intro-date"><CalendarDays size={16} />{new Intl.DateTimeFormat([], { month: 'short', day: 'numeric', year: 'numeric' }).format(new Date())}</div>
      </div>

      <div className="metric-grid">
        <Metric
          label={isEmployee ? 'Today’s attendance' : 'Attendance rate'}
          value={attendanceValue}
          detail={isEmployee ? current?.check_in_at ? `Checked in at ${timeText(current.check_in_at)}` : 'No check-in recorded' : `${summary?.present_employee_count ?? '--'} present today`}
          icon={Activity}
          tone="violet"
        />
        <Metric
          label={isEmployee ? 'Leave available' : 'Pending leave'}
          value={isEmployee ? `${summary?.leave_available_days ?? '0'} days` : summary?.pending_leave_requests ?? '--'}
          detail={isEmployee ? 'Across configured leave types' : 'Requests awaiting review'}
          icon={CalendarDays}
          tone="green"
        />
        <Metric
          label="Projects / open tasks"
          value={`${projectCount} / ${openTaskCount}`}
          detail="Visible in your authorized scope"
          icon={BriefcaseBusiness}
          tone="amber"
        />
      </div>

      {canUseSelfService && <div className="dashboard-grid">
        <section className="panel">
          <div className="section-heading">
            <div><span className="panel-index">TODAY</span><h2>Attendance</h2></div>
            <button className="text-action" onClick={() => onNavigate('attendance')}>History <ArrowRight size={15} /></button>
          </div>
          <div className="attendance-highlight">
            <span className={`attendance-mark ${current?.check_in_at ? 'attendance-on' : ''}`}><Clock3 size={20} /></span>
            <div className="attendance-copy">
              <strong>{current?.check_out_at ? 'Day complete' : current?.check_in_at ? 'You’re checked in' : 'Not checked in yet'}</strong>
              <span>{current?.check_in_at ? `Started at ${timeText(current.check_in_at)}` : 'Record your start time when your workday begins.'}</span>
            </div>
            {!current?.check_in_at
              ? <button className="primary-button" disabled={loading} onClick={() => onMark('check-in')}>Check in <ArrowRight size={15} /></button>
              : !current?.check_out_at && <button className="secondary-button" disabled={loading} onClick={() => onMark('check-out')}>Check out</button>}
          </div>
          {attendance.slice(0, 4).map((item) => <div className="attendance-row" key={item.id}><span>{new Date(`${item.work_date}T12:00:00`).toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' })}</span><span>{timeText(item.check_in_at)}</span><span>{timeText(item.check_out_at)}</span><span className={`pill pill-${item.status}`}>{item.status}</span></div>)}
          {attendance.length === 0 && <EmptyLine>No attendance recorded yet.</EmptyLine>}
        </section>
        <section className="panel">
          <div className="section-heading">
            <div><span className="panel-index">TIME AWAY</span><h2>Leave balance</h2></div>
            <button className="text-action" onClick={() => onNavigate('leave')}>Requests <ArrowRight size={15} /></button>
          </div>
          {balances.slice(0, 3).map((item) => <div className="balance-row" key={`${item.leave_type}-${item.year}`}><div className="balance-title"><strong>{item.leave_type}</strong><span>{item.available_days} days available</span></div><div className="balance-track"><span style={{ width: `${Math.min(100, Number(item.allocated_days) ? Number(item.available_days) / Number(item.allocated_days) * 100 : 0)}%` }} /></div><small>{item.used_days} used · {item.pending_days} pending</small></div>)}
          {balances.length === 0 && <EmptyState icon={CalendarDays} title="No leave types configured" text="Balances appear after policies are set up." />}
          <div className="leave-recent"><span className="panel-index">RECENT REQUESTS</span>{requests.slice(0, 2).map((item) => <div className="leave-row" key={item.id}><div><strong>{item.leave_type}</strong><small>{item.start_date} – {item.end_date}</small></div><span className={`pill pill-${item.status}`}>{item.status}</span></div>)}{requests.length === 0 && <EmptyLine>No leave requests yet.</EmptyLine>}</div>
        </section>
      </div>}

      <div className="dashboard-grid">
        <section className="panel">
          <div className="section-heading">
            <div><span className="panel-index">DELIVERY</span><h2>Projects and tasks</h2></div>
            <button className="text-action" onClick={() => onNavigate('projects')}>Projects <ArrowRight size={15} /></button>
          </div>
          {projects.slice(0, 4).map((project) => <div className="task-preview" key={project.id}><span className={`task-status task-${project.status}`} /><div><strong>{project.name}</strong><small>{project.deadline ? `Due ${project.deadline}` : 'No deadline'}</small></div><span className={`pill pill-${project.status}`}>{project.status.replaceAll('_', ' ')}</span></div>)}
          {projects.length === 0 && <EmptyLine>No projects are visible in your scope.</EmptyLine>}
          <div className="section-heading section-heading-spaced"><div><span className="panel-index">OPEN WORK</span><h2>Tasks</h2></div><button className="text-action" onClick={() => onNavigate('tasks')}>All tasks <ArrowRight size={15} /></button></div>
          {tasks.filter((task) => !['completed', 'cancelled'].includes(task.status)).slice(0, 4).map((task) => <div className="task-preview" key={task.id}><span className={`task-status task-${task.status}`} /><div><strong>{task.title}</strong><small>{task.due_date ? `Due ${task.due_date}` : 'No due date'}</small></div><span className={`pill pill-${task.status}`}>{task.status.replaceAll('_', ' ')}</span></div>)}
          {openTaskCount === 0 && <EmptyLine>No open tasks in your scope.</EmptyLine>}
        </section>
        <section className="panel">
          <div className="section-heading">
            <div><span className="panel-index">YOUR COMPANY</span><h2>People</h2></div>
            <button className="text-action" onClick={() => onNavigate('directory')}>Directory <ArrowRight size={15} /></button>
          </div>
          {directory.slice(0, 5).map((person) => <div className="person-row" key={person.id}><span className="person-avatar">{person.display_name.slice(0, 1).toUpperCase()}</span><div><strong>{person.display_name}</strong><small>{person.designation || person.department || 'Team member'}</small></div></div>)}
          {directory.length === 0 && <EmptyLine>No colleagues in your scope.</EmptyLine>}
          <div className="privacy-note"><Users size={13} /> {peopleCount} people visible in your authorized scope.</div>
        </section>
      </div>
    </section>
  )
}

function AttendancePage({ records, current, loading, onMark }) { return <section className="module-page"><div className="page-intro"><div><p className="eyebrow"><i /> PEOPLE OPERATIONS</p><h1>Attendance</h1><p className="page-subtitle">Your check-ins and workday history.</p></div>{!current?.check_in_at ? <button className="primary-button" disabled={loading} onClick={() => onMark('check-in')}><Plus size={16} /> Check in</button> : !current?.check_out_at ? <button className="primary-button" disabled={loading} onClick={() => onMark('check-out')}>Check out <ArrowRight size={16} /></button> : <span className="complete-label"><Check size={15} /> Day complete</span>}</div><section className="panel table-panel"><div className="section-heading"><div><span className="panel-index">PERSONAL RECORD</span><h2>Attendance history</h2></div><span className="table-count">{records.length} records</span></div><div className="data-table"><div className="data-table-head"><span>DATE</span><span>CHECK IN</span><span>CHECK OUT</span><span>STATUS</span></div>{records.map((item) => <div className="data-table-row" key={item.id}><strong>{new Date(`${item.work_date}T12:00:00`).toLocaleDateString([], { weekday: 'long', month: 'short', day: 'numeric', year: 'numeric' })}</strong><span>{timeText(item.check_in_at)}</span><span>{timeText(item.check_out_at)}</span><span className={`pill pill-${item.status}`}>{item.status}</span></div>)}{records.length === 0 && <EmptyState icon={Clock3} title="No attendance recorded" text="Your history starts after your first check-in." />}</div></section></section> }

function LeavePage({ balances, requests, types, form, setForm, loading, onSubmit }) { return <section className="module-page"><div className="page-intro"><div><p className="eyebrow"><i /> PEOPLE OPERATIONS</p><h1>Leave</h1><p className="page-subtitle">Your balance, requests and approval status.</p></div></div><div className="leave-layout"><section className="panel"><div className="section-heading"><div><span className="panel-index">CURRENT YEAR</span><h2>Available balance</h2></div><CalendarDays size={18} /></div>{balances.map((item) => <div className="balance-row" key={`${item.leave_type}-${item.year}`}><div className="balance-title"><strong>{item.leave_type}</strong><span>{item.available_days} of {item.allocated_days} days</span></div><div className="balance-track"><span style={{ width: `${Math.min(100, Number(item.allocated_days) ? Number(item.available_days) / Number(item.allocated_days) * 100 : 0)}%` }} /></div><small>{item.used_days} used · {item.pending_days} pending</small></div>)}{balances.length === 0 && <EmptyState icon={CalendarDays} title="No leave policies yet" text="An Admin needs to configure leave types first." />}</section><section className="panel"><div className="section-heading"><div><span className="panel-index">NEW REQUEST</span><h2>Request time away</h2></div></div>{types.length ? <form className="workspace-form" onSubmit={onSubmit}><label>Leave type<select value={form.leave_type_id} onChange={(event) => setForm({ ...form, leave_type_id: event.target.value })} required><option value="">Choose a type</option>{types.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><div className="form-two"><label>Start date<input type="date" value={form.start_date} onChange={(event) => setForm({ ...form, start_date: event.target.value })} required /></label><label>End date<input type="date" min={form.start_date} value={form.end_date} onChange={(event) => setForm({ ...form, end_date: event.target.value })} required /></label></div><label>Reason<textarea rows={3} minLength={8} maxLength={2000} placeholder="Add context for your approver" value={form.reason} onChange={(event) => setForm({ ...form, reason: event.target.value })} required /></label><button className="primary-button" disabled={loading}>{loading ? 'Submitting…' : 'Submit request'} <ArrowRight size={15} /></button></form> : <EmptyState icon={CalendarDays} title="Leave setup is incomplete" text="Leave types appear here once configured." />}</section></div><section className="panel table-panel leave-history"><div className="section-heading"><div><span className="panel-index">REQUEST HISTORY</span><h2>Your requests</h2></div><span className="table-count">{requests.length} requests</span></div><div className="data-table"><div className="data-table-head"><span>TYPE</span><span>DATES</span><span>DAYS</span><span>STATUS</span></div>{requests.map((item) => <div className="data-table-row" key={item.id}><strong>{item.leave_type}</strong><span>{item.start_date} – {item.end_date}</span><span>{item.requested_days}</span><span className={`pill pill-${item.status}`}>{item.status}</span></div>)}{requests.length === 0 && <EmptyState icon={CalendarDays} title="No requests yet" text="Submitted requests will appear here." />}</div></section></section> }

function DirectoryPage({ entries }) { const [query, setQuery] = useState(''); const filtered = entries.filter((item) => `${item.display_name} ${item.department || ''} ${item.designation || ''}`.toLowerCase().includes(query.toLowerCase())); return <section className="module-page"><div className="page-intro"><div><p className="eyebrow"><i /> YOUR COMPANY</p><h1>Directory</h1><p className="page-subtitle">Work contacts and organization details.</p></div></div><section className="panel table-panel"><div className="directory-tools"><div><span className="panel-index">PEOPLE</span><h2>Colleagues</h2></div><label className="search-field"><Search size={15} /><input placeholder="Search people" value={query} onChange={(event) => setQuery(event.target.value)} /></label></div><div className="data-table directory-table"><div className="data-table-head"><span>NAME</span><span>DEPARTMENT</span><span>DESIGNATION</span><span>EMAIL</span></div>{filtered.map((item) => <div className="data-table-row" key={item.id}><strong><span className="person-avatar">{item.display_name.slice(0, 1).toUpperCase()}</span>{item.display_name}</strong><span>{item.department || '--'}</span><span>{item.designation || '--'}</span><a href={`mailto:${item.email}`}>{item.email}</a></div>)}{filtered.length === 0 && <EmptyState icon={Users} title="No matching colleagues" text="Try another name or department." />}</div><p className="privacy-note"><LockKeyhole size={13} /> Private employee and attendance information is excluded.</p></section></section> }

function SettingsPage({ shifts, holidays, loading, onSave, onToggle, onSaveHoliday, onToggleHoliday }) {
  const [form, setForm] = useState({ name: '', starts_at: '09:00', ends_at: '17:00', grace_minutes: '10' })
  const [editingShiftId, setEditingShiftId] = useState(null)
  const [holidayForm, setHolidayForm] = useState({ holiday_date: '', name: '' })
  const [editingHolidayId, setEditingHolidayId] = useState(null)

  function editShift(shift) {
    setEditingShiftId(shift.id)
    setForm({
      name: shift.name,
      starts_at: shift.starts_at.slice(0, 5),
      ends_at: shift.ends_at.slice(0, 5),
      grace_minutes: String(shift.grace_minutes),
    })
  }

  function resetForm() {
    setEditingShiftId(null)
    setForm({ name: '', starts_at: '09:00', ends_at: '17:00', grace_minutes: '10' })
  }

  async function submit(event) {
    event.preventDefault()
    if (await onSave(editingShiftId, form)) resetForm()
  }

  function editHoliday(holiday) {
    setEditingHolidayId(holiday.id)
    setHolidayForm({ holiday_date: holiday.holiday_date, name: holiday.name })
  }

  function resetHolidayForm() {
    setEditingHolidayId(null)
    setHolidayForm({ holiday_date: '', name: '' })
  }

  async function submitHoliday(event) {
    event.preventDefault()
    if (await onSaveHoliday(editingHolidayId, holidayForm)) resetHolidayForm()
  }

  return (
    <section className="module-page">
      <div className="page-intro"><div><p className="eyebrow"><i /> ADMINISTRATION</p><h1>Settings</h1><p className="page-subtitle">Organization schedules and policies.</p></div></div>
      <section className="panel table-panel">
        <div className="section-heading"><div><span className="panel-index">ATTENDANCE</span><h2>Working shifts</h2></div><span className="table-count">{shifts.filter((shift) => shift.is_active).length} active</span></div>
        <div className="data-table">
          <div className="data-table-head"><span>SHIFT</span><span>START</span><span>END</span><span>GRACE</span></div>
          {shifts.map((shift) => <div className="data-table-row" key={shift.id}>
            <strong>{shift.name}<small className="row-subtext">{shift.is_active ? 'Active' : 'Inactive'}</small></strong>
            <span>{shift.starts_at.slice(0, 5)}</span><span>{shift.ends_at.slice(0, 5)}</span><span>{shift.grace_minutes} min</span>
            <button type="button" className="icon-button" title={`Edit ${shift.name}`} aria-label={`Edit ${shift.name}`} disabled={loading} onClick={() => editShift(shift)}><Pencil size={15} /></button>
            <button type="button" className="secondary-button compact-button" disabled={loading} onClick={() => onToggle(shift)}>{shift.is_active ? 'Deactivate' : 'Reactivate'}</button>
          </div>)}
          {shifts.length === 0 && <EmptyState icon={Clock3} title="No shifts configured" text="Create a working shift to enable shift-based attendance rules." />}
        </div>
      </section>
      <section className="panel">
        <div className="section-heading"><div><span className="panel-index">SHIFT POLICY</span><h2>{editingShiftId ? 'Edit shift' : 'Add shift'}</h2></div></div>
        <form className="workspace-form" onSubmit={submit}>
          <label>Shift name<input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} minLength={2} maxLength={120} required /></label>
          <div className="form-two"><label>Start time<input type="time" value={form.starts_at} onChange={(event) => setForm({ ...form, starts_at: event.target.value })} required /></label><label>End time<input type="time" value={form.ends_at} onChange={(event) => setForm({ ...form, ends_at: event.target.value })} required /></label></div>
          <label>Late grace period (minutes)<input type="number" min="0" max="180" value={form.grace_minutes} onChange={(event) => setForm({ ...form, grace_minutes: event.target.value })} required /></label>
          <div className="modal-actions">{editingShiftId && <button type="button" className="secondary-button" disabled={loading} onClick={resetForm}>Cancel edit</button>}<button className="primary-button" disabled={loading}>{loading ? 'Saving…' : editingShiftId ? 'Save shift' : 'Create shift'} <Check size={15} /></button></div>
        </form>
      </section>
      <section className="panel table-panel">
        <div className="section-heading"><div><span className="panel-index">CALENDAR</span><h2>Holidays</h2></div><span className="table-count">{holidays.filter((holiday) => holiday.is_active).length} active</span></div>
        <div className="data-table">
          <div className="data-table-head"><span>DATE</span><span>HOLIDAY</span><span>SCOPE</span><span>STATUS</span></div>
          {holidays.map((holiday) => <div className="data-table-row" key={holiday.id}>
            <strong>{holiday.holiday_date}</strong><span>{holiday.name}</span><span>{holiday.department_id ? 'Department' : 'Company'}</span><span>{holiday.is_active ? 'Active' : 'Inactive'}</span>
            <button type="button" className="icon-button" title={`Edit ${holiday.name}`} aria-label={`Edit ${holiday.name}`} disabled={loading} onClick={() => editHoliday(holiday)}><Pencil size={15} /></button>
            <button type="button" className="secondary-button compact-button" disabled={loading} onClick={() => onToggleHoliday(holiday)}>{holiday.is_active ? 'Deactivate' : 'Reactivate'}</button>
          </div>)}
          {holidays.length === 0 && <EmptyState icon={CalendarDays} title="No holidays configured" text="Add company holidays to calculate working days accurately." />}
        </div>
      </section>
      <section className="panel">
        <div className="section-heading"><div><span className="panel-index">HOLIDAY POLICY</span><h2>{editingHolidayId ? 'Edit holiday' : 'Add holiday'}</h2></div></div>
        <form className="workspace-form" onSubmit={submitHoliday}>
          <div className="form-two"><label>Date<input type="date" value={holidayForm.holiday_date} onChange={(event) => setHolidayForm({ ...holidayForm, holiday_date: event.target.value })} required /></label><label>Name<input value={holidayForm.name} onChange={(event) => setHolidayForm({ ...holidayForm, name: event.target.value })} minLength={2} maxLength={160} required /></label></div>
          <div className="modal-actions">{editingHolidayId && <button type="button" className="secondary-button" disabled={loading} onClick={resetHolidayForm}>Cancel edit</button>}<button className="primary-button" disabled={loading}>{loading ? 'Saving…' : editingHolidayId ? 'Save holiday' : 'Add holiday'} <Check size={15} /></button></div>
        </form>
      </section>
    </section>
  )
}

function PeoplePage({ entries, onCreate }) { return <section className="module-page"><div className="page-intro"><div><p className="eyebrow"><i /> ADMINISTRATION</p><h1>People</h1><p className="page-subtitle">Active employee directory and account setup.</p></div><button className="primary-button" onClick={onCreate}><Plus size={16} /> Add employee</button></div><section className="panel table-panel"><div className="section-heading"><div><span className="panel-index">ACTIVE PROFILES</span><h2>Employees</h2></div><span className="table-count">{entries.length} profiles</span></div><div className="data-table directory-table"><div className="data-table-head"><span>NAME</span><span>DEPARTMENT</span><span>DESIGNATION</span><span>EMAIL</span></div>{entries.map((item) => <div className="data-table-row" key={item.id}><strong><span className="person-avatar">{item.display_name.slice(0, 1).toUpperCase()}</span>{item.display_name}</strong><span>{item.department || '--'}</span><span>{item.designation || '--'}</span><a href={`mailto:${item.email}`}>{item.email}</a></div>)}{entries.length === 0 && <EmptyState icon={Users} title="No employee profiles" text="Created accounts will appear here." />}</div></section></section> }

function ProfilePage({ user, theme, onTheme, onSignOut }) { return <section className="module-page"><div className="page-intro"><div><p className="eyebrow"><i /> YOUR ACCOUNT</p><h1>Profile</h1><p className="page-subtitle">Account information and personal preferences.</p></div></div><div className="profile-layout"><section className="panel profile-card"><span className="profile-large-avatar">{user.display_name.slice(0, 1).toUpperCase()}</span><h2>{user.display_name}</h2><p>{user.email}</p><span className="profile-role">{user.role.name}</span></section><section className="panel preference-panel"><div className="section-heading"><div><span className="panel-index">PREFERENCES</span><h2>Appearance</h2></div></div><p>Theme preference is saved to your account profile.</p><div className="theme-options">{[['light', Sun, 'Light'], ['dark', Moon, 'Dark'], ['system', Command, 'System']].map(([value, Icon, label]) => <button key={value} className={`theme-option ${theme === value ? 'selected' : ''}`} onClick={() => onTheme(value)}><Icon size={17} />{label}</button>)}</div><div className="profile-security"><ShieldCheck size={17} /><div><strong>Role-verified access</strong><span>Protected requests are checked by the server.</span></div></div><button className="secondary-button signout-wide" onClick={onSignOut}><LogOut size={16} /> Sign out</button></section></div></section> }

function Modal({ title, children, onClose }) { return <div className="modal-backdrop" onClick={onClose}><section className="modal" role="dialog" aria-modal="true" aria-label={title} onClick={(event) => event.stopPropagation()}><header className="modal-header"><h2>{title}</h2><button className="icon-button" onClick={onClose} aria-label="Close dialog"><X size={18} /></button></header>{children}</section></div> }

export default App
