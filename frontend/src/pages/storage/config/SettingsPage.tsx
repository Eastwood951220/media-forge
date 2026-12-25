import { useRouterState, useNavigate } from '@tanstack/react-router'
import { Tabs } from 'antd'
import StorageConfigPage from './StorageConfigPage'
import MediaSettingsPage from '../media/MediaSettingsPage'

export default function SettingsPage() {
  const pathname = useRouterState({ select: state => state.location.pathname })
  const navigate = useNavigate()
  const media = pathname === '/storage/config/media'

  return (
    <>
      <Tabs
        activeKey={media ? 'media' : 'storage'}
        onChange={key => void navigate({ to: key === 'media' ? '/storage/config/media' : '/storage/config' })}
        items={[
          { key: 'storage', label: '云存储' },
          { key: 'media', label: 'STRM 与 Jellyfin' },
        ]}
      />
      {media ? <MediaSettingsPage /> : <StorageConfigPage />}
    </>
  )
}
