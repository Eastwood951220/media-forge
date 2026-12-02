import { useAuthStore } from '@/stores/useAuthStore'
import { useKeepAliveContext } from 'keepalive-for-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { fetchAccounts } from '@/api/sehuatang/accounts'
import { queryKeys } from '@/api/queryKeys'
export function useSehuatangAccounts() {
  const scope = useAuthStore((state) => state.sessionScope)
  const { active, _cacheKey } = useKeepAliveContext()
  const visible = active || !_cacheKey
  const client = useQueryClient()
  const query = useQuery({
    queryKey: queryKeys.sehuatang.accounts(scope),
    queryFn: fetchAccounts,
    enabled: visible,
    refetchInterval: visible ? 15000 : false,
    refetchIntervalInBackground: false,
  })
  return {
    ...query,
    refresh: () => client.invalidateQueries({ queryKey: ['sehuatang'] }),
  }
}
