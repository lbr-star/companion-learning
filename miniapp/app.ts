App({
  onLaunch() {
    const token = wx.getStorageSync('mini_token')
    if (!token) wx.reLaunch({ url: '/pages/login/index' })
  },
})
