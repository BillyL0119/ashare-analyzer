import { useEffect } from 'react'
import { Navigate } from 'react-router-dom'
import { PageSkeleton } from './ui'
import { freshLoad } from '../utils/chunkReload'
import { currentUI } from '../utils/device'

// An address the phone UI has no page for: the full site has it (news, the screener, the study centre's chart
// reading and big events), or nobody does. Nothing in the phone UI links to one inside the app, so this is the
// browser's Back or Forward: the full site moved on from such a page to a phone page (Root.jsx), and a browser may
// keep both addresses under one document. Load the address, so the full site shows it (or the server says there
// is no such page). It used to show the home page under the other page's address, and Back seemed to do nothing.
//
// Only when a load of this address gives the full site: an address the chooser hands to the phone UI and that has
// no page here would be loaded again and again, so that one goes to `to` as before.
export default function Elsewhere({ to = '/' }) {
  const full = currentUI() !== 'mobile'
  useEffect(() => { if (full) freshLoad() }, [full])
  return full ? <PageSkeleton /> : <Navigate to={to} replace />
}
