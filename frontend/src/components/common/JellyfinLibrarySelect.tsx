import { Select, type SelectProps } from 'antd'
import { useQuery } from '@tanstack/react-query'
import { listJellyfinLibrarySnapshot } from '@/api/jellyfin'

type Props = Pick<SelectProps<string>, 'value' | 'onChange' | 'size' | 'style' | 'className' | 'placeholder'>

export default function JellyfinLibrarySelect({ placeholder = '影视库筛选', ...props }: Props) {
  const query = useQuery({
    queryKey: ['jellyfin', 'librarySnapshot'],
    queryFn: listJellyfinLibrarySnapshot,
    retry: false,
  })
  return <Select<string> {...props} placeholder={placeholder} allowClear showSearch
    optionFilterProp="label" loading={query.isFetching}
    options={(query.data ?? []).map(library => ({ value: library.id, label: library.name }))} />
}
