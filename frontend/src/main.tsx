import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, Link, RouterProvider, useParams } from 'react-router-dom'
import { DubbingSetup, DubbingStudio } from './dubbing/Studio'
import { ProjectDetails } from './ProjectDetail'
import { NewProject, ProjectsPage } from './Projects'
import { Settings } from './Settings'
import { TranscriptPage } from './TranscriptPage'
import { TranslationSetup } from './translation/Setup'
import { TranslationStudio } from './translation/Studio'
import { Layout } from './ui'
import { WorkflowPage } from './Workflow'
import './index.css'

function NotFound() {
  return <div className="card empty"><h1>Page unavailable</h1><p>Open your projects to continue in the studio.</p>
    <Link className="button primary" to="/projects">View projects</Link></div>
}

function TranscriptRoute() {
  const { projectId } = useParams()
  return <TranscriptPage key={projectId} />
}

function TranslationRoute() {
  const { runId } = useParams()
  return <TranslationStudio key={runId} />
}

const router = createBrowserRouter([{
  element: <Layout />,
  errorElement: <NotFound />,
  children: [
    { index: true, element: <ProjectsPage home key="home" /> },
    { path: 'projects', element: <ProjectsPage key="projects" /> },
    { path: 'projects/new', element: <NewProject /> },
    { path: 'projects/:projectId', element: <ProjectDetails /> },
    { path: 'projects/:projectId/transcript', element: <TranscriptRoute /> },
    { path: 'projects/:projectId/translation', element: <TranslationSetup /> },
    { path: 'translations/:runId', element: <TranslationRoute /> },
    { path: 'projects/:projectId/dubbing', element: <DubbingSetup /> },
    { path: 'projects/:projectId/workflow', element: <WorkflowPage /> },
    { path: 'dubbing-runs/:runId', element: <DubbingStudio /> },
    { path: 'settings', element: <Settings /> },
    { path: '*', element: <NotFound /> },
  ],
}])

createRoot(document.getElementById('root')!).render(<StrictMode><RouterProvider router={router} /></StrictMode>)
