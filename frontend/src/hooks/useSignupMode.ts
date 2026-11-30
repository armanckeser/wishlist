import { useQuery } from "@tanstack/react-query"
import { UsersService } from "@/client"

export default function useSignupMode() {
  return useQuery({
    queryKey: ["signupMode"],
    queryFn: () => UsersService.readSignupMode(),
    staleTime: 60_000,
  })
}
